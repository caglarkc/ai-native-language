"""Shared algorithms for ECMAScript array-index and length transitions.

The host retains the actual property descriptors and performs the returned
steps in order.  Length shrink can partially succeed when a non-configurable
index prevents deletion; this must not be treated as an atomic transaction.
"""
from dataclasses import dataclass

MAX_ARRAY_LENGTH = 0xffffffff


def array_index(units):
    """Return a canonical array index, excluding the 2**32-1 property."""
    if not units or len(units) > 10 or any(unit < 48 or unit > 57 for unit in units):
        return None
    if len(units) > 1 and units[0] == 48:
        return None
    value = 0
    for unit in units:
        value = value * 10 + unit - 48
    return value if value < MAX_ARRAY_LENGTH else None


@dataclass(frozen=True)
class ShrinkPlan:
    # Descending deletion order is observable when a non-configurable key stops it.
    delete: tuple
    length: int
    success: bool


def plan_length_shrink(new_length, indexed_properties):
    """Plan deletion of (index, key, configurable) tuples for ArraySetLength.

    A failure leaves length one greater than the first non-configurable index;
    only higher configurable properties have been deleted at that point.
    """
    if type(new_length) is not int or not 0 <= new_length <= MAX_ARRAY_LENGTH:
        raise ValueError('invalid array length')
    deletions = []
    for index, key, configurable in sorted(indexed_properties, key=lambda item: item[0], reverse=True):
        if index < new_length:
            break
        if not configurable:
            return ShrinkPlan(tuple(deletions), index + 1, False)
        deletions.append(key)
    return ShrinkPlan(tuple(deletions), new_length, True)


def length_after_index_definition(old_length, index, length_writable):
    """Determine the length after a successful own-index definition.

    The caller must validate and apply the property's descriptor before storing
    this result. A non-writable length blocks defining any index at or beyond it.
    """
    if type(old_length) is not int or not 0 <= old_length <= MAX_ARRAY_LENGTH:
        raise ValueError('invalid array length')
    if type(index) is not int or not 0 <= index < MAX_ARRAY_LENGTH:
        raise ValueError('invalid array index')
    if type(length_writable) is not bool:
        raise ValueError('invalid length descriptor')
    if index >= old_length and not length_writable:
        return None
    return max(old_length, index + 1)
