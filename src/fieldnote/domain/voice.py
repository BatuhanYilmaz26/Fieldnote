"""The author's saved voice: used in every writing prompt, never as evidence."""

from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from fieldnote.domain.models import DomainModel

Phrase = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=80)]


class AuthorProfile(DomainModel):
    about: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=1000)] = ""
    opinions: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=2000)] = ""
    samples: Annotated[tuple[Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=2000)], ...], Field(max_length=5)] = ()
    avoid: Annotated[tuple[Phrase, ...], Field(max_length=40)] = ()
    interests: Annotated[tuple[Phrase, ...], Field(max_length=30)] = ()

    @field_validator("avoid", "interests", "samples")
    @classmethod
    def distinct(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(values))
