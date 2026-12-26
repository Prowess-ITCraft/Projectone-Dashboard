"""Files travel as base64 text inside JSON, which is a third longer than the file."""

MIB = 1024 * 1024


def encoded_length(size: int) -> int:
    """How many base64 characters a file of `size` bytes becomes."""
    return (size + 2) // 3 * 4


def megabytes_of(length: int) -> int:
    """The other way round, for messages: the whole MB of file that this many base64 characters hold."""
    return length * 3 // 4 // MIB
