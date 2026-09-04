from pydantic import BaseModel, Field


class ExtractedTopic(BaseModel):
    title: str
    description: str = ""


class ExtractedModule(BaseModel):
    module_name: str
    topics: list[ExtractedTopic]


class ExtractedSyllabus(BaseModel):
    subject_name: str
    subject_code: str
    modules: list[ExtractedModule]


class SyllabusImportConfirmRequest(BaseModel):
    subject_name: str = Field(min_length=1)
    subject_code: str = Field(min_length=1, max_length=50)
    modules: list[ExtractedModule]


class SyllabusImportResult(BaseModel):
    subject_id: int
    topics_created: int
