from typing import Annotated

from pydantic import BaseModel, Field


class RecommendationSeed(BaseModel):
    movie_id: int = Field(gt=0)
    weight: float = Field(default=1.0, ge=0.1, le=5.0)


class PersonalizedRequest(BaseModel):
    seeds: list[RecommendationSeed] = Field(min_length=1, max_length=20)
    limit: int = Field(default=20, ge=1, le=50)
    exclude_ids: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=10_000)
