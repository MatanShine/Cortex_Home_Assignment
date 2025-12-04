"""
Schemas for the API.
"""
from pydantic import BaseModel
from typing import Optional, List, Dict

class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, str]] = []
    employee_id: Optional[str] = None
    employee_name: Optional[str] = None


class ReasoningStep(BaseModel):
    thought: str
    action: str
    observation: str


class ChatResponse(BaseModel):
    message: str
    reasoning_steps: List[ReasoningStep] = []
    employee_id: Optional[str] = None
    employee_name: Optional[str] = None
