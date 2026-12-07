"""A read-only attribute that forwards to a field of a group.

A record with many fields keeps them in a few frozen groups, so that
each class holds few attributes, and still answers to the flat name of
every field: `board.device` reads `board.identity.device`.
"""

from dataclasses import dataclass
from typing import Any, cast


@dataclass
class Delegate[Value]:
    """The attribute `name` of the group `group` of the owner.

    Parameters
    ----------
    group : str
        The attribute of the owner that holds the group.
    name : str or None, optional
        The attribute of the group; the name this one is bound to when
        None.
    """

    group: str
    name: str | None = None

    def __set_name__(self, owner: type, name: str) -> None:
        """Take the name the class binds this attribute to.

        Parameters
        ----------
        owner : type
            The class that holds the attribute; unused.
        name : str
            The name of the attribute in the class.
        """
        del owner
        if self.name is None:
            self.name = name

    def __get__(self, instance: object | None, owner: type) -> Value:
        """Read the field of the group.

        Parameters
        ----------
        instance : object or None
            The owner, None when read from the class.
        owner : type
            The class of the owner; unused.

        Returns
        -------
        Value
            The value of the field in the group; this attribute itself
            when read from the class, which only tools do.
        """
        del owner
        if instance is None:
            return cast("Value", self)
        group: Any = getattr(instance, self.group)
        value: Value = getattr(group, str(self.name))
        return value
