#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Aakaar Pipeline Orchestrator
Production-grade orchestration with state management, checkpoints, and human gates.
"""

import uuid
import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)


class PipelineStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    WAITING = "waiting"


class GateType(Enum):
    NONE = "none"
    GATE_1 = "gate_1"  # SOW approval
    GATE_2 = "gate_2"  # Architecture approval
    GATE_3 = "gate_3"  # Delivery approval


AGENT_PHASES = {
    "sequential_intelligence": [
        "agent1",
        "agent2",
        "agent3",
        "agent4",
        "agent5",
        "agent6",
    ],
    "parallel_research": ["agent4b", "agent4c", "agent4d"],
    "sequential_critique": ["agent11"],
    "sequential_delivery": ["agent12"],
    "learning": ["agent13"],
}

PARALLEL_EXECUTION_GROUPS = {
    "research": ["agent4b", "agent4c", "agent4d"],
    "execution": ["agent7", "agent8", "agent9", "agent10"],
}

SEQUENTIAL_AFTER_PARALLEL = {
    "research": "agent5",
    "execution": "agent11",
}


@dataclass
class AgentExecution:
    """Execution record for a single agent"""

    agent_id: str
    agent_name: str
    status: AgentStatus
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    input_data: Dict[str, Any] = field(default_factory=dict)
    output_data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    retries: int = 0
    max_retries: int = 3


@dataclass
class Gate:
    """Human approval gate"""

    gate_type: GateType
    status: AgentStatus
    approved: bool = False
    feedback: str = ""
    approved_by: str = ""
    approved_at: Optional[datetime] = None


@dataclass
class PipelineState:
    """Complete pipeline state"""

    project_id: str
    project_name: str
    status: PipelineStatus
    current_agent: Optional[str] = None
    gate: Optional[Gate] = None

    brd_text: str = ""
    requirements: Dict[str, Any] = field(default_factory=dict)
    scope: Dict[str, Any] = field(default_factory=dict)
    sow: Dict[str, Any] = field(default_factory=dict)
    architecture: Dict[str, Any] = field(default_factory=dict)
    plan: Dict[str, Any] = field(default_factory=dict)
    implementation: Dict[str, Any] = field(default_factory=dict)
    critic_review: Dict[str, Any] = field(default_factory=dict)
    delivery: Dict[str, Any] = field(default_factory=dict)

    agent_executions: List[AgentExecution] = field(default_factory=list)

    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None

    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "project_name": self.project_name,
            "status": self.status.value,
            "current_agent": self.current_agent,
            "gate": {
                "type": self.gate.gate_type.value if self.gate else None,
                "status": self.gate.status.value if self.gate else None,
                "approved": self.gate.approved if self.gate else False,
                "feedback": self.gate.feedback if self.gate else "",
            }
            if self.gate
            else None,
            "progress": self._calculate_progress(),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "completed_at": self.completed_at.isoformat()
            if self.completed_at
            else None,
            "brd_text": self.brd_text,
            "requirements": self.requirements,
            "scope": self.scope,
            "sow": self.sow,
            "architecture": self.architecture,
            "plan": self.plan,
            "implementation": self.implementation,
            "critic_review": self.critic_review,
            "delivery": self.delivery,
        }

    def _calculate_progress(self) -> float:
        """Calculate pipeline progress percentage"""
        if self.status == PipelineStatus.COMPLETED:
            return 100.0
        if self.status == PipelineStatus.FAILED:
            return 0.0

        stages = {
            "agent1": 5,
            "agent2": 10,
            "agent3": 15,
            "agent4": 20,
            "gate_1": 22,
            "agent4b": 25,
            "agent4c": 28,
            "agent4d": 30,
            "agent5": 40,
            "gate_2": 42,
            "agent6": 45,
            "agent7": 55,
            "agent8": 65,
            "agent9": 75,
            "agent10": 80,
            "agent11": 85,
            "gate_3": 87,
            "agent12": 95,
            "agent13": 100,
        }

        if self.current_agent:
            return stages.get(self.current_agent, 0)
        return 0


class PipelineOrchestrator:
    """
    Production-grade orchestrator with:
    - State management
    - Agent chaining
    - Human gates
    - Error recovery
    - Checkpointing
    - Logging
    """

    def __init__(self, state_dir: str = "./pipeline_state"):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(exist_ok=True)
        self._states: Dict[str, PipelineState] = {}
        self._agents = self._initialize_agents()
        logger.info("Pipeline Orchestrator initialized")

    def _initialize_agents(self) -> Dict[str, Callable]:
        """Initialize all agent handlers"""
        return {
            "agent1": self._run_agent1,
            "agent2": self._run_agent2,
            "agent3": self._run_agent3,
            "agent4": self._run_agent4,
            "agent4b": self._run_agent4b,
            "agent4c": self._run_agent4c,
            "agent4d": self._run_agent4d,
            "agent5": self._run_agent5,
            "agent6": self._run_agent6,
            "agent7": self._run_agent7,
            "agent8": self._run_agent8,
            "agent9": self._run_agent9,
            "agent10": self._run_agent10,
            "agent11": self._run_agent11,
            "agent12": self._run_agent12,
            "agent13": self._run_agent13,
        }

    def _clear_all_projects(self) -> None:
        """Remove all existing project states from memory and disk."""
        self._states.clear()
        for f in self.state_dir.glob("proj_*.json"):
            try:
                f.unlink()
            except Exception as e:
                logger.warning(f"Could not delete state file {f}: {e}")
        logger.info("Cleared all previous project states")

    def create_project(self, project_name: str, brd_text: str) -> str:
        """Create new project pipeline — clears all previous projects first."""
        # Each new upload starts fresh; old projects should not linger
        self._clear_all_projects()

        project_id = f"proj_{uuid.uuid4().hex[:12]}"

        state = PipelineState(
            project_id=project_id,
            project_name=project_name,
            status=PipelineStatus.PENDING,
            brd_text=brd_text,
        )

        self._states[project_id] = state
        self._save_state(state)

        logger.info(f"Created project: {project_id}")
        return project_id

    async def start_pipeline(self, project_id: str) -> Dict[str, Any]:
        """Start or resume pipeline"""
        state = self._get_state(project_id)
        if not state:
            return {"error": "Project not found"}

        if state.status == PipelineStatus.COMPLETED:
            return {"error": "Pipeline already completed"}

        # Don't override WAITING_APPROVAL — gate must be approved via approve_gate()
        if state.status == PipelineStatus.WAITING_APPROVAL:
            gate_type = state.gate.gate_type.value if state.gate else "unknown"
            return {
                "status": state.status.value,
                "gate": gate_type,
                "message": f"Waiting for {gate_type} approval",
                "project_id": state.project_id,
            }

        # Don't allow concurrent pipeline execution
        if state.status == PipelineStatus.RUNNING:
            return {
                "status": state.status.value,
                "message": "Pipeline already running",
                "project_id": state.project_id,
            }

        state.status = PipelineStatus.RUNNING
        state.updated_at = datetime.now()

        try:
            return await self._execute_next_agent(state)
        except Exception as e:
            state.status = PipelineStatus.FAILED
            logger.error(f"Pipeline failed: {e}")
            return {"error": str(e)}

    async def _execute_next_agent(self, state: PipelineState) -> Dict[str, Any]:
        """Execute next agent(s) in pipeline with hybrid parallel execution"""
        import inspect

        if state.gate and state.gate.status == AgentStatus.WAITING:
            if not state.gate.approved:
                return {
                    "status": state.status.value,
                    "gate": state.gate.gate_type.value,
                    "message": f"Waiting for {state.gate.gate_type.value} approval",
                    "project_id": state.project_id,
                }

        agent_sequence = [
            "agent1",
            "agent2",
            "agent3",
            "agent4",
            "agent4b",
            "agent4c",
            "agent4d",
            "agent5",
            "agent6",
            "agent7",
            "agent8",
            "agent9",
            "agent10",
            "agent11",
            "agent12",
            "agent13",
        ]

        gate_sequence = {
            "agent4": GateType.GATE_1,
            "agent6": GateType.GATE_2,
            "agent11": GateType.GATE_3,  # Pause AFTER critic review, BEFORE GitHub push
        }

        i = 0
        if state.current_agent:
            try:
                i = agent_sequence.index(state.current_agent)
            except ValueError:
                i = 0

        while i < len(agent_sequence):
            agent_id = agent_sequence[i]

            # Skip parallel research sub-agents if SOW not ready
            if agent_id in ["agent4b", "agent4c", "agent4d"] and not state.sow:
                logger.info(f"Skipping {agent_id} - no SOW yet")
                i += 1
                continue

            # Skip architecture-dependent agent if no architecture yet
            if agent_id == "agent6" and not state.architecture.get("system_components"):
                logger.info(f"Skipping {agent_id} - no architecture yet")
                i += 1
                continue

            # Parallel research group (4b, 4c, 4d) — run in parallel, then advance to agent5
            if agent_id == "agent4b":
                await self._execute_parallel_research(state, agent_sequence, i)
                # Advance past 4b, 4c, 4d to agent5
                try:
                    i = agent_sequence.index("agent5")
                except ValueError:
                    i += 3
                continue

            # Skip 4c and 4d — already handled by parallel research
            if agent_id in ["agent4c", "agent4d"]:
                i += 1
                continue

            # Parallel execution group (7-10) + agent11 — advance to agent12 after
            if agent_id == "agent7":
                await self._execute_parallel_execution(state, agent_sequence, i)
                try:
                    i = agent_sequence.index("agent12")
                except ValueError:
                    i += 6
                continue

            # Skip 8-11 — already handled by parallel execution
            if agent_id in ["agent8", "agent9", "agent10", "agent11"]:
                i += 1
                continue

            # --- Regular single-agent execution ---
            execution = AgentExecution(
                agent_id=agent_id,
                agent_name=self._get_agent_name(agent_id),
                status=AgentStatus.RUNNING,
                started_at=datetime.now(),
            )

            state.current_agent = agent_id
            state.agent_executions.append(execution)
            self._save_state(state)

            agent_succeeded = False
            last_error = ""
            agent_func = self._agents[agent_id]

            for attempt in range(execution.max_retries):
                try:
                    if inspect.iscoroutinefunction(agent_func):
                        result = await agent_func(state)
                    else:
                        result = agent_func(state)

                    execution.status = AgentStatus.COMPLETED
                    execution.completed_at = datetime.now()
                    execution.output_data = result
                    agent_succeeded = True
                    break

                except Exception as e:
                    last_error = str(e)
                    execution.retries = attempt + 1
                    logger.warning(
                        f"Agent {agent_id} attempt {attempt + 1}/{execution.max_retries} failed: {e}"
                    )

            if not agent_succeeded:
                execution.status = AgentStatus.FAILED
                execution.error = last_error
                state.status = PipelineStatus.FAILED
                logger.error(f"Agent {agent_id} failed permanently: {last_error}")
                self._save_state(state)
                return {"error": f"Agent {agent_id} failed: {last_error}"}

            self._update_state_with_agent_output(state, agent_id, result)
            state.updated_at = datetime.now()
            self._save_state(state)

            # Check if this agent triggers a gate (AFTER successful execution)
            gate_type = gate_sequence.get(agent_id)
            if gate_type:
                # Store the NEXT agent so approve_gate resumes from there
                next_i = i + 1
                if next_i < len(agent_sequence):
                    state.current_agent = agent_sequence[next_i]
                gate = Gate(gate_type=gate_type, status=AgentStatus.WAITING)
                state.gate = gate
                state.status = PipelineStatus.WAITING_APPROVAL
                state.updated_at = datetime.now()
                self._save_state(state)

                return {
                    "status": state.status.value,
                    "gate": gate_type.value,
                    "message": f"Approval needed for {gate_type.value}",
                    "project_id": state.project_id,
                    "current_agent": agent_id,
                }

            i += 1

        state.status = PipelineStatus.COMPLETED
        state.completed_at = datetime.now()
        state.updated_at = datetime.now()
        self._save_state(state)

        return {
            "status": state.status.value,
            "progress": 100,
            "project_id": state.project_id,
            "message": "Pipeline completed successfully",
        }

    async def _execute_parallel_research(
        self, state: PipelineState, agent_sequence: List[str], start_index: int
    ) -> Dict[str, Any]:
        """Execute research agents (4B, 4C, 4D) in parallel"""
        import asyncio

        research_agents = ["agent4b", "agent4c", "agent4d"]
        logger.info(f"Starting parallel research agents: {research_agents}")

        async def run_agent(agent_id: str) -> tuple[str, Dict[str, Any], Optional[str]]:
            execution = AgentExecution(
                agent_id=agent_id,
                agent_name=self._get_agent_name(agent_id),
                status=AgentStatus.RUNNING,
                started_at=datetime.now(),
            )
            state.current_agent = agent_id
            state.agent_executions.append(execution)
            self._save_state(state)

            try:
                agent_func = self._agents[agent_id]
                import inspect

                if inspect.iscoroutinefunction(agent_func):
                    result = await agent_func(state)
                else:
                    result = agent_func(state)
                execution.status = AgentStatus.COMPLETED
                execution.completed_at = datetime.now()
                execution.output_data = result
                self._update_state_with_agent_output(state, agent_id, result)
                state.updated_at = datetime.now()
                self._save_state(state)
                return agent_id, result, None
            except Exception as e:
                execution.status = AgentStatus.FAILED
                execution.error = str(e)
                self._save_state(state)
                return agent_id, {}, str(e)

        results = await asyncio.gather(
            *[run_agent(agent_id) for agent_id in research_agents],
            return_exceptions=True,
        )

        errors = []
        for result in results:
            if isinstance(result, Exception):
                errors.append(str(result))
            elif isinstance(result, tuple) and len(result) >= 3 and result[2]:
                errors.append(result[2])

        if errors:
            logger.warning(f"Some research agents had errors: {errors}")

        return {
            "status": state.status.value,
            "project_id": state.project_id,
            "message": "Research phase completed",
            "parallel_results": {
                "agent4b": "completed",
                "agent4c": "completed",
                "agent4d": "completed",
            },
            "current_agent": "agent5",
        }

    async def _execute_parallel_execution(
        self, state: PipelineState, agent_sequence: List[str], start_index: int
    ) -> Dict[str, Any]:
        """Execute execution agents (7-10) sequentially with proper state passing"""
        import asyncio

        execution_agents = ["agent7", "agent8", "agent9", "agent10"]
        logger.info(f"Starting sequential execution agents: {execution_agents}")

        errors = []

        for agent_id in execution_agents:
            execution = AgentExecution(
                agent_id=agent_id,
                agent_name=self._get_agent_name(agent_id),
                status=AgentStatus.RUNNING,
                started_at=datetime.now(),
            )
            state.current_agent = agent_id
            state.agent_executions.append(execution)
            self._save_state(state)

            try:
                agent_func = self._agents[agent_id]
                import inspect

                if inspect.iscoroutinefunction(agent_func):
                    result = await agent_func(state)
                else:
                    result = agent_func(state)

                execution.status = AgentStatus.COMPLETED
                execution.completed_at = datetime.now()
                execution.output_data = result
                self._update_state_with_agent_output(state, agent_id, result)
                state.updated_at = datetime.now()
                self._save_state(state)
                logger.info(f"Agent {agent_id} completed successfully")

            except Exception as e:
                execution.status = AgentStatus.FAILED
                execution.error = str(e)
                self._save_state(state)
                errors.append(f"{agent_id}: {str(e)}")
                logger.error(f"Agent {agent_id} failed: {e}")

        if errors:
            logger.warning(f"Some execution agents had errors: {errors}")

        # Now run agent 11 (Critic) sequentially
        logger.info("Running Critic Agent (agent11)...")

        execution = AgentExecution(
            agent_id="agent11",
            agent_name=self._get_agent_name("agent11"),
            status=AgentStatus.RUNNING,
            started_at=datetime.now(),
        )
        state.current_agent = "agent11"
        state.agent_executions.append(execution)
        self._save_state(state)

        try:
            agent_func = self._agents["agent11"]
            import inspect

            if inspect.iscoroutinefunction(agent_func):
                result11 = await agent_func(state)
            else:
                result11 = agent_func(state)

            execution.status = AgentStatus.COMPLETED
            execution.completed_at = datetime.now()
            execution.output_data = result11
            self._update_state_with_agent_output(state, "agent11", result11)
            state.updated_at = datetime.now()
            self._save_state(state)
            logger.info("Agent 11 (Critic) completed")
        except Exception as e:
            execution.status = AgentStatus.FAILED
            execution.error = str(e)
            self._save_state(state)
            logger.error(f"Agent 11 (Critic) failed: {e}")

        return {
            "status": state.status.value,
            "project_id": state.project_id,
            "message": "Execution phase completed",
            "parallel_results": {
                "agent7": "completed",
                "agent8": "completed",
                "agent9": "completed",
                "agent10": "completed",
                "agent11": "completed",
            },
            "current_agent": "agent12",
        }

    async def approve_gate(
        self,
        project_id: str,
        approved: bool,
        feedback: str = "",
        approved_by: str = "system",
    ) -> Dict[str, Any]:
        """Approve or reject a gate"""
        state = self._get_state(project_id)
        if not state:
            return {"error": "Project not found"}

        if not state.gate:
            return {"error": "No gate pending"}

        state.gate.approved = approved
        state.gate.feedback = feedback
        state.gate.approved_by = approved_by
        state.gate.approved_at = datetime.now()
        state.gate.status = AgentStatus.COMPLETED if approved else AgentStatus.FAILED

        if not approved:
            state.status = PipelineStatus.PAUSED
            state.updated_at = datetime.now()
            self._save_state(state)
            return {
                "status": state.status.value,
                "message": "Gate rejected - pipeline paused",
            }

        # state.current_agent was already set to the next agent before the gate triggered
        state.status = PipelineStatus.RUNNING
        state.gate = None
        state.updated_at = datetime.now()
        self._save_state(state)

        # Run the pipeline continuation in the background so the API responds immediately.
        # The frontend polls /api/projects/{id} for status updates.
        import asyncio

        async def _run_safe():
            try:
                await self._execute_next_agent(state)
            except Exception as exc:
                state.status = PipelineStatus.FAILED
                state.updated_at = datetime.now()
                self._save_state(state)
                logger.error(f"Background pipeline task failed: {exc}")

        asyncio.create_task(_run_safe())

        return {
            "status": state.status.value,
            "message": "Gate approved — pipeline continuing",
            "project_id": state.project_id,
        }

    def get_project_status(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get current project status"""
        state = self._get_state(project_id)
        if not state:
            return None

        result = state.to_dict()

        if state.current_agent:
            execs = [
                e for e in state.agent_executions if e.agent_id == state.current_agent
            ]
            if execs:
                result["current_agent"] = {
                    "id": execs[-1].agent_id,
                    "name": execs[-1].agent_name,
                    "status": execs[-1].status.value,
                }

        return result

    def list_projects(self) -> List[Dict[str, Any]]:
        """List all projects"""
        return [s.to_dict() for s in self._states.values()]

    def _get_state(self, project_id: str) -> Optional[PipelineState]:
        """Get or load state"""
        if project_id in self._states:
            return self._states[project_id]

        state_file = self.state_dir / f"{project_id}.json"
        if state_file.exists():
            try:
                with open(state_file) as f:
                    data = json.load(f)

                    # Load gate if present
                    gate = None
                    if data.get("gate"):
                        gate_data = data["gate"]
                        gate = Gate(
                            gate_type=GateType(gate_data["type"]),
                            status=AgentStatus(gate_data["status"]),
                            approved=gate_data.get("approved", False),
                            feedback=gate_data.get("feedback", ""),
                            approved_by=gate_data.get("approved_by", ""),
                        )

                    state = PipelineState(
                        project_id=data["project_id"],
                        project_name=data["project_name"],
                        status=PipelineStatus(data["status"]),
                        current_agent=data.get("current_agent"),
                        gate=gate,
                        brd_text=data.get("brd_text", ""),
                        requirements=data.get("requirements", {}),
                        scope=data.get("scope", {}),
                        sow=data.get("sow", {}),
                        architecture=data.get("architecture", {}),
                        plan=data.get("plan", {}),
                        implementation=data.get("implementation", {}),
                        critic_review=data.get("critic_review", {}),
                        delivery=data.get("delivery", {}),
                    )
                    self._states[project_id] = state
                    return state
            except Exception as e:
                logger.error(f"Failed to load state: {e}")
        return None

    def _save_state(self, state: PipelineState) -> None:
        """Save state to disk"""
        self._states[state.project_id] = state

        state_file = self.state_dir / f"{state.project_id}.json"
        with open(state_file, "w") as f:
            json.dump(state.to_dict(), f, indent=2, default=str)

    def _update_state_with_agent_output(
        self, state: PipelineState, agent_id: str, output: Dict[str, Any]
    ) -> None:
        """Update state with agent output"""
        if agent_id == "agent1":
            state.metadata["parsed_document"] = output
        elif agent_id == "agent2":
            state.requirements = output
        elif agent_id == "agent3":
            state.scope = output
        elif agent_id == "agent4":
            state.sow = output
        elif agent_id == "agent5":
            state.architecture = output
        elif agent_id == "agent6":
            state.plan = output
        elif agent_id in ["agent7", "agent8", "agent9", "agent10"]:
            if not state.implementation:
                state.implementation = {}
            state.implementation[agent_id] = output
        elif agent_id == "agent11":
            state.critic_review = output
        elif agent_id == "agent12":
            state.delivery = output

    def _get_agent_name(self, agent_id: str) -> str:
        names = {
            "agent1": "Document Parser",
            "agent2": "Requirements Extractor",
            "agent3": "Scope Definer",
            "agent4": "SOW Generator",
            "agent4b": "Stack Identifier",
            "agent4c": "Research Agent",
            "agent4d": "Pattern Matcher",
            "agent5": "Lead Architect",
            "agent6": "Planner",
            "agent7": "Database Agent",
            "agent8": "Backend Agent",
            "agent9": "Frontend Agent",
            "agent10": "DevOps Agent",
            "agent11": "Critic Agent",
            "agent12": "Delivery Agent",
            "agent13": "Librarian",
        }
        return names.get(agent_id, agent_id)

    def _run_agent1(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 1 - Document Parser"""
        logger.info("Running Agent 1: Document Parser")
        from backend.intelligence.agent1_doc_parser import DocumentParserAgent

        agent = DocumentParserAgent()
        result = agent.parse_raw_text(state.brd_text, source_name=state.project_name)

        return agent.to_dict(result)

    def _run_agent2(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 2 - Requirements Extractor"""
        logger.info("Running Agent 2: Requirements Extractor")
        from backend.intelligence.agent2_extractor import RequirementsExtractorAgent

        agent = RequirementsExtractorAgent()

        feedback = ""
        if state.gate and state.gate.feedback:
            feedback = state.gate.feedback

        return agent.extract_all(state.brd_text, feedback)

    def _run_agent3(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 3 - Scope Definer"""
        logger.info("Running Agent 3: Scope Definer")
        from backend.intelligence.agent3_scope import ScopeDefinerAgent

        agent = ScopeDefinerAgent()

        # Prefer the full markdown produced by agent2 (full context approach)
        requirements_text = (
            state.requirements.get("requirements_markdown")
            or json.dumps(state.requirements.get("functional_requirements", []))
        )

        return agent.define_scope(state.brd_text, requirements_text)

    def _run_agent4(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 4 - SOW Generator"""
        logger.info("Running Agent 4: SOW Generator")
        from backend.intelligence.agent4_sow import SOWGeneratorAgent

        agent = SOWGeneratorAgent()

        # Nemotron has 1M context — pass full content without truncation
        scope_text = (
            state.scope.get("scope_markdown")
            or json.dumps(state.scope)
        )
        requirements_text = (
            state.requirements.get("requirements_markdown")
            or json.dumps(state.requirements)
        )

        return agent.generate_sow(state.brd_text, requirements_text, scope_text)

    def _run_agent4b(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 4B - Stack Identifier"""
        logger.info("Running Agent 4B: Stack Identifier")
        from backend.intelligence.agent4b_stack_identifier import StackIdentifierAgent

        agent = StackIdentifierAgent()
        return agent.identify_stack(state.requirements)

    def _run_agent4c(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 4C - Research Agent"""
        logger.info("Running Agent 4C: Research Agent")
        from backend.intelligence.agent4c_research import ResearchAgent

        agent = ResearchAgent()

        tech_stack = state.sow.get("tech_stack", [])
        return agent.conduct_research({"stack_recommendations": tech_stack})

    def _run_agent4d(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 4D - Pattern Matcher"""
        logger.info("Running Agent 4D: Pattern Matcher")
        from backend.intelligence.agent4d_pattern_matcher import PatternMatcherAgent

        agent = PatternMatcherAgent()
        return agent.match_patterns(state.requirements)

    def _run_agent5(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 5 - Lead Architect"""
        logger.info("Running Agent 5: Lead Architect")
        from backend.intelligence.agent5_architect import LeadArchitectAgent

        agent = LeadArchitectAgent()

        # Nemotron has 1M context — pass full content without truncation
        sow_text = json.dumps(state.sow)
        requirements_text = (
            state.requirements.get("requirements_markdown")
            or json.dumps(state.requirements)
        )
        scope_text = (
            state.scope.get("scope_markdown")
            or json.dumps(state.scope)
        )

        return agent.create_architecture(
            sow_text,
            requirements_text,
            scope_text,
        )

    def _run_agent6(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 6 - Planner"""
        logger.info("Running Agent 6: Planner")
        from backend.intelligence.agent6_planner import PlannerAgent

        agent = PlannerAgent()

        # Pass scope so module-per-chunk WBS uses the correct in-scope module list
        return agent.create_plan(
            state.architecture,
            state.sow.get("tech_stack", {}),
            state.requirements,
            scope=state.scope,
        )

    async def _run_agent7(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 7 - Database Agent"""
        logger.info("Running Agent 7: Database Agent")
        from backend.execution.agent7_database import DatabaseAgent

        agent = DatabaseAgent()
        return await agent.implement_database(
            architecture=state.architecture,
            tech_stack=state.sow.get("tech_stack", {}),
            requirements=state.requirements,
            brd_text=getattr(state, "brd_text", ""),
            scope=state.scope,
            feedback="",
        )

    async def _run_agent8(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 8 - Backend Agent"""
        logger.info("Running Agent 8: Backend Agent")
        from backend.execution.agent8_backend import BackendAgent

        agent = BackendAgent()
        db_files = state.implementation.get("agent7", {}).get("generated_files", {})
        return await agent.implement_backend(
            architecture=state.architecture,
            tech_stack=state.sow.get("tech_stack", {}),
            requirements=state.requirements,
            brd_text=getattr(state, "brd_text", ""),
            scope=state.scope,
            db_generated_files=db_files,
            feedback="",
        )

    async def _run_agent9(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 9 - Frontend Agent"""
        logger.info("Running Agent 9: Frontend Agent")
        from backend.execution.agent9_frontend import FrontendAgent

        agent = FrontendAgent()
        db_files = state.implementation.get("agent7", {}).get("generated_files", {})
        be_files = state.implementation.get("agent8", {}).get("generated_files", {})
        return await agent.implement_frontend(
            architecture=state.architecture,
            tech_stack=state.sow.get("tech_stack", {}),
            requirements=state.requirements,
            brd_text=getattr(state, "brd_text", ""),
            scope=state.scope,
            db_generated_files=db_files,
            backend_generated_files=be_files,
            feedback="",
        )

    async def _run_agent10(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 10 - DevOps Agent"""
        logger.info("Running Agent 10: DevOps Agent")
        from backend.execution.agent10_devops import DevOpsAgent

        agent = DevOpsAgent()
        db_files = state.implementation.get("agent7", {}).get("generated_files", {})
        be_files = state.implementation.get("agent8", {}).get("generated_files", {})
        fe_files = state.implementation.get("agent9", {}).get("generated_files", {})
        return await agent.implement_devops(
            architecture=state.architecture,
            tech_stack=state.sow.get("tech_stack", {}),
            requirements=state.requirements,
            brd_text=getattr(state, "brd_text", ""),
            scope=state.scope,
            db_generated_files=db_files,
            backend_generated_files=be_files,
            frontend_generated_files=fe_files,
            feedback="",
        )

    async def _run_agent11(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 11 - Critic Agent"""
        logger.info("Running Agent 11: Critic Agent")
        from backend.execution.agent11_critic import CriticAgent

        agent = CriticAgent()
        db_files = state.implementation.get("agent7", {}).get("generated_files", {})
        be_files = state.implementation.get("agent8", {}).get("generated_files", {})
        fe_files = state.implementation.get("agent9", {}).get("generated_files", {})
        ops_files = state.implementation.get("agent10", {}).get("generated_files", {})
        wbs = state.architecture.get("wbs", {}) if isinstance(state.architecture, dict) else {}
        return await agent.review(
            architecture=state.architecture,
            requirements=state.requirements,
            wbs=wbs,
            brd_text=getattr(state, "brd_text", ""),
            db_generated_files=db_files,
            backend_generated_files=be_files,
            frontend_generated_files=fe_files,
            devops_generated_files=ops_files,
            feedback="",
        )

    async def _run_agent12(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 12 - Delivery Agent"""
        logger.info("Running Agent 12: Delivery Agent")
        from backend.execution.agent12_delivery import DeliveryAgent, DeliveryResult
        import os

        agent = DeliveryAgent()

        project_info = {
            "name": state.project_name,
            "project_name": state.project_name,
            "client": state.requirements.get("project_meta", {}).get("client", "Unknown"),
        }

        github_token = os.getenv("GITHUB_TOKEN", "")
        github_username = os.getenv("GITHUB_USERNAME", os.getenv("GITHUB_ORG", ""))
        repo_name = f"aakaar-{state.project_id}"

        result = agent.deliver(
            project_info=project_info,
            requirements=state.requirements,
            architecture=state.architecture,
            sow=state.sow or {},
            scope=state.scope or {},
            implementation=state.implementation,
            critic_report=state.critic_review or {},
            github_token=github_token,
            github_username=github_username,
            repo_name=repo_name,
        )

        if isinstance(result, DeliveryResult):
            return {
                "success": result.success,
                "github_url": result.github_url,
                "commit_sha": result.commit_sha,
                "audit_trail_markdown": result.audit_trail_markdown,
                "audit_trail_path": result.audit_trail_markdown[:200] + "…",  # compat with report.tsx
                "files_pushed": result.files_pushed,
                "error": result.error,
            }
        return result

    def _run_agent13(self, state: PipelineState) -> Dict[str, Any]:
        """Run Agent 13 - Librarian"""
        logger.info("Running Agent 13: Pattern Librarian")
        from backend.learning.agent13_librarian import LibrarianAgent

        agent = LibrarianAgent()

        return agent.extract_patterns(
            state.requirements, state.architecture, state.implementation
        )


orchestrator = PipelineOrchestrator()
