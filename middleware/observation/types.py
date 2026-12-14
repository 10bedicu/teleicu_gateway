from datetime import datetime
from enum import Enum
from typing import Dict, List, NewType, Optional

from django.utils.timezone import now
from pydantic import BaseModel, Field, RootModel, field_serializer

DeviceID = NewType("DeviceID", str)


class ObservationID(str, Enum):
    HEART_RATE = "heart-rate"
    ST = "ST"
    SPO2 = "SpO2"
    PULSE_RATE = "pulse-rate"
    RESPIRATORY_RATE = "respiratory-rate"
    BODY_TEMPERATURE1 = "body-temperature1"
    BODY_TEMPERATURE2 = "body-temperature2"
    BLOOD_PRESSURE = "blood-pressure"
    WAVEFORM = "waveform"
    DEVICE_CONNECTION = "device-connection"
    WAVEFORM_II = "waveform_II"
    WAVEFORM_PLETH = "waveform_Pleth"
    WAVEFORM_RESPIRATION = "waveform_Respiration"


class Coding(BaseModel):
    """Represents a code from a code system"""

    system: str | None = None
    version: str | None = None
    code: str
    display: str | None = None


class ObservationValueType(str, Enum):
    boolean = "boolean"
    decimal = "decimal"
    integer = "integer"
    string = "string"
    date = "date"
    datetime = "dateTime"
    time = "time"


class ObservationValue(BaseModel):
    value: str | None = None
    unit: Coding | None = None


class ObservationStatus(str, Enum):
    final = "final"
    amended = "amended"
    entered_in_error = "entered_in_error"


VitalSignsCoding = Coding(
    code="vital-signs",
    system="http://terminology.hl7.org/CodeSystem/observation-category",
    display="Vital Signs",
)

HL7_OBSERVATION_INTERPRETATION_SYSTEM = (
    "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
)


class ReferenceRange(BaseModel):
    min: float | None = None
    max: float | None = None
    unit: str | None = None
    interpretation: str
    value: str | None = None


class ObservationWriteSpec(BaseModel):
    status: ObservationStatus = ObservationStatus.final
    category: Coding = VitalSignsCoding
    main_code: Coding
    effective_datetime: datetime
    value_type: ObservationValueType
    value: ObservationValue
    note: str | None = None
    reference_range: list[ReferenceRange] = []
    interpretation: dict = {}


class Status(str, Enum):
    FINAL = "final"
    LEADS_OFF = "Message-Leads Off"
    MEASUREMENT_INVALID = "Message-Measurement Invalid"
    TACHY_CARDIA = "Message-Tachy Cardia"
    PROBE_UNPLUGGED = "Message-Probe Unplugged"
    CONNECTED = "Connected"
    DISCONNECTED = "Disconnected"


class Interpretation(str, Enum):
    NORMAL = "normal"
    LOW = "low"
    HIGH = "high"
    NA = "NA"


class WaveName(str, Enum):
    I = "I"
    II = "II"
    III = "III"
    LEAD_I = "Lead I"
    LEAD_II = "Lead II"
    LEAD_III = "Lead III"
    AVR = "aVR"
    AVL = "aVL"
    AVF = "aVF"
    V1 = "V1"
    V2 = "V2"
    V3 = "V3"
    V4 = "V4"
    V5 = "V5"
    V6 = "V6"
    PLETH = "Pleth"
    RESPIRATION = "Respiration"


class BloodPressure(BaseModel):
    value: Optional[float] = None
    unit: Optional[str] = None
    interpretation: Optional[Interpretation] = None
    low_limit: Optional[float] = Field(default=None, alias="low-limit")
    high_limit: Optional[float] = Field(default=None, alias="high-limit")


def get_current_time():
    return now()


class Observation(BaseModel):
    observation_id: ObservationID
    device_id: str
    date_time: datetime = Field(alias="date-time")
    patient_id: str = Field(alias="patient-id")
    patient_name: Optional[str] = Field(default=None, alias="patient-name")
    status: str = None
    value: Optional[float] = None
    unit: Optional[str] = None
    interpretation: Optional[Interpretation] = None
    low_limit: Optional[float] = Field(default=None, alias="low-limit")
    high_limit: Optional[float] = Field(default=None, alias="high-limit")
    systolic: Optional[BloodPressure] = None
    diastolic: Optional[BloodPressure] = None
    map: Optional[BloodPressure] = None
    wave_name: Optional[WaveName] = Field(default=None, alias="wave-name")
    resolution: Optional[str] = None
    sampling_rate: Optional[str] = Field(default=None, alias="sampling rate")
    data_baseline: Optional[float] = Field(default=None, alias="data-baseline")
    data_low_limit: Optional[float] = Field(default=None, alias="data-low-limit")
    data_high_limit: Optional[float] = Field(default=None, alias="data-high-limit")
    data: Optional[str] = None
    taken_at: datetime = Field(exclude=True, default_factory=get_current_time)

    @field_serializer("date_time")
    def serialize_dt(self, dt: datetime, _info):
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    class Config:
        populate_by_name = True


class ObservationList(RootModel):
    root: List[Observation]


class BloodPressureDailyRound(BaseModel):
    systolic: Optional[float] = None
    diastolic: Optional[float] = None
    # mean: Optional[float] = None


class DailyRoundObservation(BaseModel):
    spo2: Optional[float] = None
    ventilator_spo2: Optional[float] = None
    resp: Optional[float] = None
    pulse: Optional[float] = None
    temperature: Optional[float] = None
    temperature_measured_at: Optional[datetime] = None
    bp: Optional[BloodPressureDailyRound] = {}
    taken_at: Optional[datetime] = None
    rounds_type: Optional[str] = None
    is_parsed_by_ocr: Optional[bool] = None


class StaticObservation(BaseModel):
    observations: Dict[ObservationID, List[Observation]]
    last_updated: datetime


class MonitorOptions(BaseModel):
    slug: str
    options: Optional[Dict]


class DataDumpRequest(BaseModel):
    data: List[Observation]
    key: str
    monitor_options: MonitorOptions
