"""Allow-list command models (pydantic v2). Bounds mirror window.CaseLens in neuropath_web/app.js."""
from typing import Annotated, Any, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

OPACITY_MIN, OPACITY_MAX = 0.03, 0.60
VIEWS = ("front", "back", "left", "right", "top", "bottom", "home")
ALLOWED_COMMANDS = ("focus_tumor", "set_camera_view", "set_modality", "set_slice_position", "highlight_segmentation",
                    "set_brain_opacity", "show_structure", "hide_structure", "reset_view")
ERROR_CODES = ("unknown_command", "invalid_args", "out_of_range", "unavailable", "busy", "stale_command", "no_such_viewer", "ambiguous_viewer")
Viewer = Literal["left", "right", "active"]      # which panel a command or state request targets; "active" = the panel the user last used
Side = Literal["left", "right"]

# Keys are descriptor identifiers (lowercase ascii). Whether a key exists in the loaded case is decided by the viewer.
Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
ModalityName = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,24}$")]
Coord = Annotated[float, Field(strict=True, ge=-2000, le=2000, allow_inf_nan=False)]
VoxIndex = Annotated[int, Field(strict=True, ge=0, le=4095)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FocusTumorArgs(Strict):
    mode: Optional[Key] = None


class SetCameraViewArgs(Strict):
    view: Literal["front", "back", "left", "right", "top", "bottom", "home"]


class SetModalityArgs(Strict):
    modality: ModalityName


class SetSlicePositionArgs(Strict):
    mm: Optional[tuple[Coord, Coord, Coord]] = None
    vox: Optional[tuple[VoxIndex, VoxIndex, VoxIndex]] = None

    @model_validator(mode="after")
    def exactly_one(self):
        if (self.mm is None) == (self.vox is None):
            raise ValueError("give exactly one of mm or vox")
        return self


class StructureArgs(Strict):
    structure: Key


class SetBrainOpacityArgs(Strict):
    value: Annotated[float, Field(strict=True, ge=OPACITY_MIN, le=OPACITY_MAX, allow_inf_nan=False)]


class NoArgs(Strict):
    pass


def _cmd(name, args_model):
    ns = {"__annotations__": {"name": Literal[name], "args": args_model, "viewer": Viewer}, "model_config": ConfigDict(extra="forbid"),
          "args": Field(default_factory=args_model), "viewer": "active"}
    return type("Cmd_" + name, (BaseModel,), ns)


FocusTumor = _cmd("focus_tumor", FocusTumorArgs)
SetCameraView = _cmd("set_camera_view", SetCameraViewArgs)
SetModality = _cmd("set_modality", SetModalityArgs)
SetSlicePosition = _cmd("set_slice_position", SetSlicePositionArgs)
HighlightSegmentation = _cmd("highlight_segmentation", StructureArgs)
SetBrainOpacity = _cmd("set_brain_opacity", SetBrainOpacityArgs)
ShowStructure = _cmd("show_structure", StructureArgs)
HideStructure = _cmd("hide_structure", StructureArgs)
ResetView = _cmd("reset_view", NoArgs)

Command = Annotated[Union[FocusTumor, SetCameraView, SetModality, SetSlicePosition, HighlightSegmentation,
                          SetBrainOpacity, ShowStructure, HideStructure, ResetView], Field(discriminator="name")]
command_adapter = TypeAdapter(Command)


class LoadCaseRequest(Strict):
    case_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
    viewer: Viewer = "active"


class ChatTurn(Strict):
    role: Literal["user", "assistant"]
    text: Annotated[str, Field(max_length=4000)]
class ViewerRef(Strict):
    id: Literal["left", "right"]
    case_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
class ChatRequest(Strict):
    message: Annotated[str, Field(min_length=1, max_length=2000)]
    mode: Literal["agent", "plain"] = "agent"
    case_id: Optional[Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]] = None
    viewers: Annotated[list[ViewerRef], Field(max_length=2)] = Field(default_factory=list)   # snapshot of what each panel shows
    active: Optional[Side] = None                                                            # the panel the user last used (the AI target)
    history: Annotated[list[ChatTurn], Field(max_length=12)] = Field(default_factory=list)
class FeedbackRequest(Strict):
    rating: Literal["up", "down"]
    question: Annotated[str, Field(min_length=1, max_length=2000)]
    answer: Annotated[str, Field(max_length=12000)]
    case_id: Optional[Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]] = None
class ViewerError(BaseModel):
    code: str
    message: str


class CommandResult(BaseModel):
    viewer: Optional[Side] = None          # the panel that ran (or refused) the command; state is that panel's schema-1 state
    ok: bool
    error: Optional[ViewerError] = None
    state: dict[str, Any]
    verified: bool
    mismatches: list[str]


class ReplyMessage(Strict):
    type: Literal["reply"]
    id: Annotated[str, Field(max_length=64)]
    ok: bool
    error: Optional[ViewerError] = None
    state: dict[str, Any]
    case_id: Optional[Annotated[str, Field(max_length=64)]] = None      # case the target panel had open when it answered
    viewer: Optional[Side] = None                                       # panel that answered; state is then that panel's schema-1 state
    seq: Optional[Annotated[int, Field(strict=True, ge=0)]] = None
    session_id: Optional[Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]] = None
class HelloMessage(BaseModel):
    type: Literal["hello"]
    viewer_id: Annotated[str, Field(max_length=64)] = "viewer"
    session_id: Optional[Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]] = None
    case_id: Optional[Annotated[str, Field(max_length=64)]] = None
    state: dict[str, Any] = Field(default_factory=dict)
class StateMessage(BaseModel):
    type: Literal["state"]
    state: dict[str, Any]
    case_id: Optional[Annotated[str, Field(max_length=64)]] = None


def to_wire(cmd) -> dict:
    """Wire form of a validated command: only the keys that were set, so the viewer's own key checks pass."""
    return {"name": cmd.name, "args": cmd.args.model_dump(exclude_none=True), "viewer": cmd.viewer}
