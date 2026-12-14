"""Flow engine: loads each flow folder and moves the session between steps.

    flows/<flow>/flow.md                  the entry point: marks the folder as a flow (frontmatter below)
    flows/<flow>/steps/<step>.md          one file per step
    flows/<flow>/functions/<name>.py      one flow function per file: `def <name>(session, ...)` plus its SCHEMA

There is no registry: a step lists function names, and the loader opens functions/<name>.py for each.

flow.md frontmatter (any body is notes for maintainers; the model never sees it):

    ---
    entry: identify_patient                # the step the flow starts at
    description: Book a new appointment.   # shown in the catalog, with the step outline built from step summaries
    ---

Each step file has YAML frontmatter and a prompt body:

    ---
    summary: Verify the patient's identity.  # one line for the catalog outline
    functions: [search_patient]     # functions/<name>.py files the model may call in this step
    transitions:                    # outcome returned by a function -> next step, or `exit` when the flow is done
      one_match: choose_specialty
    await_user: true                # optional: offer this step's functions only after a new user message
    ---
    Prompt for the model at this step...

The model never picks the next step. A flow function returns {"outcome": ...} and code looks it up in `transitions`.
`await_user` makes a step wait for the user: in the turn the step is entered (e.g. right after a slot is held),
its functions are hidden, so the model can only reply, and they appear once the user answers.
"""

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import yaml

from agent.session import Session

FLOWS_DIR = Path(__file__).resolve().parent.parent / "flows"
EXIT = "exit"  # transition target that completes the flow


@dataclass
class Step:
    name: str
    summary: str
    prompt: str
    functions: List[str] = field(default_factory=list)
    transitions: Dict[str, str] = field(default_factory=dict)
    await_user: bool = False  # functions hidden until a user message arrives after the step is entered


@dataclass
class Flow:
    name: str
    description: str
    entry: str
    steps: Dict[str, Step]
    functions: Dict[str, Callable] = field(default_factory=dict)
    schemas: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def outline(self) -> List[Step]:
        """Steps in the order they're reached from the entry step, for the catalog."""
        order, queue = [], [self.entry]
        while queue:
            name = queue.pop(0)
            if name in order:
                continue
            order.append(name)
            queue.extend(target for target in self.steps[name].transitions.values() if target != EXIT)
        return [self.steps[name] for name in order]


def parse_frontmatter(path: Path) -> tuple:
    """Returns (frontmatter dict, prompt body)."""
    text = path.read_text()
    if not text.startswith("---"):
        raise ValueError(f"{path}: missing YAML frontmatter")
    _, frontmatter, body = text.split("---", 2)
    return yaml.safe_load(frontmatter) or {}, body.strip()


def load_function(flow_dir: Path, name: str) -> tuple:
    """Import flows/<flow>/functions/<name>.py by path. Returns (function, SCHEMA). Raises ValueError if the file,
    the function or its SCHEMA is missing, or the SCHEMA names a different function."""
    path = flow_dir / "functions" / f"{name}.py"
    if not path.exists():
        raise ValueError(f"flow {flow_dir.name}: function {name} has no file functions/{name}.py")
    spec = importlib.util.spec_from_file_location(f"flows.{flow_dir.name}.functions.{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    func, schema = getattr(module, name, None), getattr(module, "SCHEMA", None)
    if not callable(func) or schema is None:
        raise ValueError(f"flow {flow_dir.name}: functions/{name}.py needs a function {name} and a SCHEMA")
    if schema["function"]["name"] != name:
        raise ValueError(f"flow {flow_dir.name}: functions/{name}.py SCHEMA is named {schema['function']['name']}")
    return func, schema


def load_flow(flow_dir: Path) -> Flow:
    """Load one flow and check it: an entry step that exists, a description, a summary per step, a file with a
    function and SCHEMA for every function a step names, and transitions to real steps. Raises ValueError, so
    mistakes show up at startup."""
    flow = flow_dir.name
    meta, _ = parse_frontmatter(flow_dir / "flow.md")
    steps = {}
    for path in sorted((flow_dir / "steps").glob("*.md")):
        step_meta, prompt = parse_frontmatter(path)
        steps[path.stem] = Step(name=path.stem, summary=step_meta.get("summary", ""), prompt=prompt,
                                functions=step_meta.get("functions") or [],
                                transitions=step_meta.get("transitions") or {},
                                await_user=bool(step_meta.get("await_user", False)))
    if meta.get("entry") not in steps:
        raise ValueError(f"flow {flow}: flow.md entry {meta.get('entry')!r} is not a step")
    if not meta.get("description"):
        raise ValueError(f"flow {flow}: flow.md needs a description")
    functions, schemas = {}, {}
    for step in steps.values():
        if not step.summary:
            raise ValueError(f"flow {flow}, step {step.name}: missing summary")
        for name in step.functions:
            if name not in functions:
                functions[name], schemas[name] = load_function(flow_dir, name)
        for outcome, target in step.transitions.items():
            if target != EXIT and target not in steps:
                raise ValueError(f"flow {flow}, step {step.name}: outcome {outcome} goes to unknown step {target}")
    return Flow(name=flow, description=meta["description"], entry=meta["entry"], steps=steps,
                functions=functions, schemas=schemas)


def load_flows(flows_dir: Path) -> Dict[str, Flow]:
    """Every folder under flows_dir with a flow.md is a flow; flow.md is its entry point."""
    if not flows_dir.exists():
        return {}
    return {d.name: load_flow(d) for d in sorted(flows_dir.iterdir()) if (d / "flow.md").is_file()}


def position(session: Session) -> str:
    """Where the session is, for debug output and traces: "<flow>/<step>", or "general" outside a flow."""
    return f"{session.flow}/{session.step}" if session.flow else "general"


def transition_reason(name: str, arguments: Dict[str, Any], result: Dict[str, Any]) -> str:
    """Why the position changed: the outcome matched in the step's `transitions`, or the flow tool that moved it."""
    if result.get("outcome"):
        return f"outcome {result['outcome']}"
    if name == "exit_flow":
        return f"exit_flow: {arguments.get('reason', '')}"
    return name


def current_step(flows: Dict[str, Flow], session: Session) -> Optional[Step]:
    if session.flow is None:
        return None
    return flows[session.flow].steps[session.step]


def start(flows: Dict[str, Flow], session: Session, name: str) -> Dict[str, Any]:
    """Enter a flow at its entry step. Flow data from any earlier flow is dropped; the verified patient is kept."""
    if name not in flows:
        return {"success": False, "error": f"Unknown flow: {name}. Available: {', '.join(flows)}"}
    session.flow, session.step, session.flow_data = name, flows[name].entry, {}
    session.step_entered_turn = session.user_turn
    return {"success": True, "flow": name, "step": session.step}


def leave(session: Session) -> None:
    """Back to general mode. Drops flow data (slots, availability); keeps the verified patient."""
    session.flow, session.step, session.flow_data = None, None, {}


def advance(flows: Dict[str, Flow], session: Session, result: Dict[str, Any]) -> None:
    """Move to the next step if the function's outcome has a transition in the current step."""
    step = current_step(flows, session)
    target = step.transitions.get(result.get("outcome")) if step else None
    if target == EXIT:
        leave(session)
    elif target:
        session.step = target
        session.step_entered_turn = session.user_turn


def step_functions_offered(step: Step, session: Session) -> List[str]:
    """The step's functions the model may call now. An await_user step offers none in the turn it was entered."""
    if step.await_user and session.user_turn <= session.step_entered_turn:
        return []
    return step.functions


def catalog_prompt(flows: Dict[str, Flow]) -> str:
    """Shown outside flows: what each flow is for and its steps, without the step prompts."""
    lines = ["# Flows", "Start the flow that matches what the user wants with start_flow. Available flows:"]
    for flow in flows.values():
        lines.append(f"- {flow.name}: {flow.description}")
        lines.extend(f"  {i}. {step.summary}" for i, step in enumerate(flow.outline(), 1))
    return "\n".join(lines)


def step_prompt(flows: Dict[str, Flow], session: Session) -> str:
    """Shown inside a flow: the current step's prompt only."""
    flow, step = flows[session.flow], current_step(flows, session)
    return (f"# Current flow: {flow.name} (step: {step.name})\n"
            f"{step.prompt}\n\n"
            "# Leaving this flow\n"
            "If the step above says what to do in a situation (e.g. hand off), do that instead. Otherwise, "
            "call exit_flow before replying when the user:\n"
            "- won't or can't give what this step needs, or says no, stop, never mind or cancel;\n"
            "- asks about something this step isn't for, even a quick question.\n"
            "After exit_flow, in the same turn: answer, start another flow, or hand off. "
            "Never stay in the flow just to chat.")
