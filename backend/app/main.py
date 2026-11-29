from ai_module.downtime_classifier import classify_downtime_event

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from data_processing.oee_calculator import calculate_oee
from data_processing.dataset_loader import analyze_shift


app = FastAPI(
    title="OEE Shift Analyzer",
    description="AI-powered industrial OEE monitoring system",
    version="0.1.0"
)


class OEERequest(BaseModel):
    planned_time: float = Field(gt=0)
    operating_time: float = Field(ge=0)
    total_count: int = Field(ge=0)
    good_count: int = Field(ge=0)
    ideal_cycle_time: float = Field(gt=0)


@app.get("/")
def root():
    return {
        "message": "OEE Shift Analyzer API",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.post("/api/oee/calculate")
def calculate_oee_endpoint(data: OEERequest):
    try:
        return calculate_oee(
            planned_time=data.planned_time,
            operating_time=data.operating_time,
            total_count=data.total_count,
            good_count=data.good_count,
            ideal_cycle_time=data.ideal_cycle_time
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

@app.get("/api/shifts/{shift_id}/analysis")
def get_shift_analysis(shift_id: str):
    try:
        result = analyze_shift(shift_id)

        #Classify every downtime event
        for event in result["downtime_events"]:
            classification = classify_downtime_event(event)
            event["classification"] = classification

        #Calculate downttimetotals by AI category
        downtime_by_cause= {}

        for event in result["downtime_events"]:
            category = event["classification"]["category"]
            duration = event["duration_minutes"]

            downtime_by_cause[category] = (downtime_by_cause.get(category, 0) + duration)

        result["downtime_by_cause"] = downtime_by_cause

        return result
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
