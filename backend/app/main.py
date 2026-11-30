from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel, Field

from data_processing.oee_calculator import calculate_oee
from data_processing.dataset_loader import analyze_shift
from data_processing.postgres_shifts import ShiftStoreUnavailable
from ai_module.downtime_classifier import classify_downtime_event
from ai_module.corrections import (
    save_correction,
    get_corrections
)


app = FastAPI(
    title="OEE Shift Analyzer",
    description="AI-powered industrial OEE monitoring system",
    version="0.2.0"
)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static"
)


class OEERequest(BaseModel):
    planned_time: float = Field(gt=0)
    operating_time: float = Field(ge=0)
    total_count: int = Field(ge=0)
    good_count: int = Field(ge=0)
    ideal_cycle_time: float = Field(gt=0)


class CorrectionRequest(BaseModel):
    event_start: str
    corrected_category: str
    comment: str = ""


@app.get("/")
def root():
    return FileResponse(FRONTEND_DIR / "index.html")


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

        # Get saved supervisor corrections
        corrections = get_corrections(shift_id)

        corrections_by_start = {
            item["event_start"]: item
            for item in corrections
        }

        downtime_by_cause = {}

        for event in result["downtime_events"]:
            # Original AI classification
            ai_classification = classify_downtime_event(event)

            event["classification"] = ai_classification

            # Apply supervisor correction if available
            correction = corrections_by_start.get(event["start"])

            if correction:
                event["supervisor_correction"] = correction
                event["final_category"] = correction["corrected_category"]
            else:
                event["final_category"] = ai_classification["category"]

            # Calculate totals using the final category
            category = event["final_category"]
            duration = event["duration_minutes"]

            downtime_by_cause[category] = (
                downtime_by_cause.get(category, 0) + duration
            )

        result["downtime_by_cause"] = downtime_by_cause

        return result

    except ShiftStoreUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.post("/api/shifts/{shift_id}/corrections")
def create_correction(
    shift_id: str,
    data: CorrectionRequest
):
    try:
        result = analyze_shift(shift_id)

        # Find the downtime event
        event = next(
            (
                item for item in result["downtime_events"]
                if item["start"] == data.event_start
            ),
            None
        )

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Downtime event not found"
            )

        # Determine original AI category
        classification = classify_downtime_event(event)

        # Save supervisor correction
        save_correction(
            shift_id=shift_id,
            event_start=data.event_start,
            original_category=classification["category"],
            corrected_category=data.corrected_category,
            comment=data.comment
        )

        return {
            "message": "Correction saved successfully",
            "shift_id": shift_id,
            "event_start": data.event_start,
            "original_category": classification["category"],
            "corrected_category": data.corrected_category
        }

    except ShiftStoreUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/api/shifts/{shift_id}/corrections")
def list_corrections(shift_id: str):
    return {
        "shift_id": shift_id,
        "corrections": get_corrections(shift_id)
    }
