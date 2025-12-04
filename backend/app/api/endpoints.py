"""
API endpoints for the application.
"""
from fastapi import APIRouter, HTTPException
from app.schemas.api_schemas import ChatRequest, ChatResponse, ReasoningStep
from app.agent import app

api_router = APIRouter()

@api_router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    try:
        # Our agent uses user_input, not messages
        # For now, we'll just use the current message and ignore history
        # (the agent is stateless and doesn't maintain conversation context)
        
        # Invoke agent with the current user message
        inputs = {"user_input": request.message}
        result = app.invoke(inputs)
        
        # Get response from the 'final' key
        response_text = result.get("final", "")
        
        # Extract reasoning steps from the result
        reasoning_steps_raw = result.get("reasoning_steps", [])
        reasoning_steps = [
            ReasoningStep(
                thought=step.get("thought", ""),
                action=step.get("action", ""),
                observation=step.get("observation", ""),
            )
            for step in reasoning_steps_raw
        ]
        
        return ChatResponse(
            message=response_text,
            reasoning_steps=reasoning_steps
        )
    except Exception as e:
        # Log the error for debugging
        print(f"Error in chat endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))