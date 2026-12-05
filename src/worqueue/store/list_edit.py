"""How an edit changes a list field (dependencies, labels, or links): items added and removed, or the whole list replaced.

It also holds how merging two names (labels or buckets) joins their links.
"""

from collections.abc import Callable
from dataclasses import Field, dataclass, replace
from typing import Any, ClassVar, Protocol

from worqueue.store.errors import WorqueueError
from worqueue.store.task import Link


@dataclass(frozen=True)
class ListEdit[T, K]:
    """How an edit changes one list field (``depends_on``, ``labels``, or ``links``).

    Items are told apart by ``key``: the item itself, or a link's location.

    Attributes
    ----------
    add : tuple
        Items to add to the end, in order. One whose key is already there replaces
        that item where it is.
    remove : tuple
        Keys of the items to take out.
    clear : bool
        Start from an empty list.
    whole : tuple or None
        The whole new list, resolved against the file read under the lock.
    key : Callable
        Returns an item's key.
    """

    add: tuple[T, ...]
    remove: tuple[K, ...]
    clear: bool
    whole: tuple[T, ...] | None
    key: Callable[[T], K]


class LinkEdit(Protocol):
    """An edit that changes links, as ``TaskEdit`` and ``LabelEdit`` do: a dataclass, which ``resolved_links`` replaces.

    Attributes
    ----------
    add_links : tuple of Link
        Links to add to the end, in order.
    remove_links : tuple of str
        Locations of the links to take out.
    clear_links : bool
        Start the links from none.
    links : tuple of Link or None
        The whole new list of links, or None.
    """

    # What makes it a dataclass for ``dataclasses.replace``.
    __dataclass_fields__: ClassVar[dict[str, Field[Any]]]

    @property
    def add_links(self) -> tuple[Link, ...]:
        """Links to add to the end, in order."""

    @property
    def remove_links(self) -> tuple[str, ...]:
        """Locations of the links to take out."""

    @property
    def clear_links(self) -> bool:
        """Whether to start the links from none."""

    @property
    def links(self) -> tuple[Link, ...] | None:
        """The whole new list of links, or None."""


def itself[T](item: T) -> T:
    """Return ``item``: the key of an item told apart by its value.

    Parameters
    ----------
    item : T
        The item.

    Returns
    -------
    T
        ``item``.
    """
    return item


def link_location(link: Link) -> str:
    """Return a link's location: the key a link is told apart by.

    Parameters
    ----------
    link : Link
        The link.

    Returns
    -------
    str
        Its location.
    """
    return link.url


def link_change(edit: LinkEdit) -> ListEdit[Link, str]:
    """Return how ``edit`` changes ``links``.

    Parameters
    ----------
    edit : LinkEdit
        The edit.

    Returns
    -------
    ListEdit of (Link, str)
        Its links, told apart by their locations.
    """
    return ListEdit(edit.add_links, edit.remove_links, edit.clear_links, edit.links, link_location)


def link_conflict(url: str) -> str:
    """Return the error of a link's location both added and removed.

    Parameters
    ----------
    url : str
        The location.

    Returns
    -------
    str
        The error message.
    """
    return f"リンク {url} を足しつつ外すことはできません"


def check_list_options[T, K](field: str, change: ListEdit[T, K], conflict: Callable[[K], str]) -> None:
    """Raise if ``change`` has contradicting options for ``field``.

    Parameters
    ----------
    field : str
        The field's name, for the messages.
    change : ListEdit
        The change to check.
    conflict : Callable
        Returns the error of an item's key both added and removed.

    Raises
    ------
    ValueError
        For options a caller must not combine.
    WorqueueError
        With ``conflict(key)`` for an item both added and removed.
    """
    if change.remove and change.clear:
        raise ValueError(f"cannot set both remove_{field} and clear_{field}")
    if change.whole is not None and (change.add or change.remove or change.clear):
        raise ValueError(f"cannot set {field} with another {field} option")
    for item in change.add:
        if change.key(item) in change.remove:
            raise WorqueueError(conflict(change.key(item)))


def resolved_links[E: LinkEdit](edit: E, current: tuple[Link, ...]) -> E:
    """Return ``edit`` with the whole ``links`` turned into what to remove from ``current`` and add.

    Parameters
    ----------
    edit : LinkEdit
        The edit, a frozen dataclass.
    current : tuple of Link
        The links read under the lock.

    Returns
    -------
    LinkEdit
        ``edit`` (of the same type) as it is when it has no whole ``links``, else
        with ``links`` None and what to add and remove.
    """
    if edit.links is None:
        return edit
    add, remove = difference(current, link_change(edit))
    return replace(edit, links=None, add_links=add, remove_links=remove)


def difference[T, K](current: tuple[T, ...], change: ListEdit[T, K]) -> tuple[tuple[T, ...], tuple[K, ...]]:
    """Return what turns ``current`` into ``change.whole``: the items to add, and the keys to remove.

    The items of the whole list not in ``current`` are added (one whose key is
    already there replaces that item), and the keys of ``current`` not in the whole
    list are removed.

    Parameters
    ----------
    current : tuple
        The list now.
    change : ListEdit
        The change, with the whole new list (none counts as empty).

    Returns
    -------
    tuple of (tuple, tuple)
        The items to add, and the keys to remove.
    """
    whole = change.whole or ()
    keys = {change.key(i) for i in whole}
    return tuple(i for i in whole if i not in current), tuple(change.key(i) for i in current if change.key(i) not in keys)


def edited_list[T, K](current: tuple[T, ...], change: ListEdit[T, K]) -> tuple[T, ...]:
    """Return a list field after ``change``: clear, remove, replace the items whose key is added, then add the rest.

    Of the items added with the same key, the first counts.

    Parameters
    ----------
    current : tuple
        The list now.
    change : ListEdit
        The change, without a whole new list.

    Returns
    -------
    tuple
        The list after the change.
    """
    if not (change.clear or change.remove or change.add):
        return current
    added: dict[K, T] = {}
    for item in change.add:
        added.setdefault(change.key(item), item)
    kept = () if change.clear else tuple(added.get(change.key(i), i) for i in current if change.key(i) not in change.remove)
    kept_keys = {change.key(i) for i in kept}
    return kept + tuple(item for key, item in added.items() if key not in kept_keys)


def merged_links(kept: tuple[Link, ...], merged: tuple[Link, ...]) -> tuple[Link, ...]:
    """Return the links of a name merged into another: those of ``kept``, then those of ``merged`` whose location ``kept`` lacks.

    Parameters
    ----------
    kept : tuple of Link
        The links of the name that stays.
    merged : tuple of Link
        The links of the name merged into it.

    Returns
    -------
    tuple of Link
        The links after the merge.
    """
    locations = {link_location(link) for link in kept}
    return kept + tuple(link for link in merged if link_location(link) not in locations)
