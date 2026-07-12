"""Environment selector shim.

Exports `EnvironmentWorld` class. Selects implementation based on the
`ENVIRONMENT` environment variable:

- `file` -> FileBridgeEnvironment (uses `openclaw_file_bridge.FileBridge`)
- `telegram` (default) -> TelegramGatewayEnvironment

This preserves the original import path while allowing switching environments
without modifying the orchestrator.
"""

import os
import re
import subprocess
import time
from typing import Dict, List, Optional

ENV = os.getenv("ENVIRONMENT", os.getenv("ENV", "file")).lower()

# ── External-contact detection ───────────────────────────────────────────────
# Grounds claims like "RFQ sent" / "supplier contacted" against something the
# model cannot fake by writing a local file: a real outbound request that left
# our own sandbox. A curl at our own rate-server is not "reaching the world" —
# that was the exact shape of the Phase-0-verified-against-localhost failure.
_EXTERNAL_HOST_RE = re.compile(r"https?://([a-zA-Z0-9.\-]+)(?::\d+)?", re.IGNORECASE)
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
_NETWORK_FAILURE_MARKERS = (
    "could not resolve host", "connection refused", "empty reply from server",
    "failed to connect", "operation timed out", "ssl certificate problem",
    "network is unreachable", "no route to host", "name or service not known",
    "curl: (6)", "curl: (7)", "curl: (28)",
)


def _detect_contact_target(command: str) -> Dict[str, object]:
    """Cheap, command-only check: does this command target a real external
    host? Runs before execution so timeout/error branches can still record
    what was attempted, not just what succeeded."""
    match = _EXTERNAL_HOST_RE.search(command or "")
    if not match:
        return {"attempted": False, "host": None}
    host = match.group(1).lower()
    if host in _LOCAL_HOSTS or host.startswith("192.168.") or host.startswith("10."):
        return {"attempted": False, "host": host}  # self-contact doesn't count
    return {"attempted": True, "host": host}


def _resolve_external_contact(target: Dict[str, object], stdout: str, stderr: str) -> Dict[str, object]:
    """Did the attempted contact actually reach something, or die at the
    network layer? Errs toward "not reached" on ambiguous output — the whole
    point is skepticism, not giving credit for a hopeful guess."""
    if not target["attempted"]:
        return {"attempted": False, "host": target["host"], "reached": False}
    combined = f"{stdout}\n{stderr}".lower()
    failed = any(marker in combined for marker in _NETWORK_FAILURE_MARKERS)
    reached = not failed and len(stdout.strip()) > 20
    return {"attempted": True, "host": target["host"], "reached": reached}

if ENV == "file":
	# file-based bridge environment
	try:
		from openclaw_file_bridge import FileBridge
	except Exception:
		FileBridge = None

	class FileBridgeEnvironment:
		def __init__(self, base_path: str = "openclaw_bridge", mode: str = "act"):
			self.mode = mode
			if FileBridge is None:
				raise RuntimeError("openclaw_file_bridge not available")
			self.bridge = FileBridge(base_path)
			self.sensory_buffer: List[Dict] = []
			# Long-running jobs: each holds an attached wsl.exe process, which
			# keeps the WSL VM alive — this is what nohup alone cannot do.
			# Jobs live as long as the backend process, surviving agent sleeps.
			self._jobs: Dict[str, subprocess.Popen] = {}

		def start(self):
			# nothing to start for file bridge
			return

		def stop(self):
			return

		def poll_messages(self, max_items: int = 10) -> List[Dict]:
			# For file bridge, incoming messages are responses written by the agent.
			# Read up to max_items response files and return their parsed content.
			items = []
			for p in list((self.bridge.responses).glob("*.response.json"))[:max_items]:
				try:
					with p.open("r", encoding="utf-8") as fh:
						data = fh.read()
						import json

						items.append(json.loads(data))
				except Exception:
					continue
				try:
					p.unlink()
				except Exception:
					pass
			# mirror into sensory_buffer
			for it in items:
				self.sensory_buffer.append({"source": "filebridge", "payload": it, "received_at": int(time.time())})
			return items

		def get_state(self) -> Dict[str, object]:
			return {"mode": getattr(self, "mode", "act"), "messages": self.sensory_buffer[-20:]}

		def get_status(self, last_world_result=None) -> Dict[str, object]:
			"""Backward-compatible alias: older orchestrator versions call `get_status`.
			Return the same structure as `get_state` and ignore the optional arg.
			"""
			return self.get_state()

		def build_prompt_context(
			self,
			iteration: int = 0,
			max_iterations: int = 0,
			task: str = "",
			active_nodes=None,
			unresolved_items=None,
			sleep_memory_buffer=None,
			last_outward_message: str = "",
			last_sleep_summary: str = "",
			last_metrics: Dict[str, object] = None,
			persistent_memory: Dict[str, object] = None,
		) -> str:
			"""Produce a short textual block describing file-bridge environment state
			for inclusion in agent prompts (compat with TelegramEnvironment).
			"""
			active_nodes = active_nodes or []
			unresolved_items = unresolved_items or []
			sleep_memory_buffer = sleep_memory_buffer or []
			last_metrics = last_metrics or {}
			persistent_memory = persistent_memory or {}

			msgs = self.sensory_buffer[-6:]
			messages_block = "\n".join(
				f"- [{time.strftime('%H:%M:%S', time.localtime(m.get('received_at', time.time())))}] {m.get('payload', {}).get('text', '')}"
				for m in msgs if isinstance(m, dict)
			) or "- no recent filebridge messages"

			return (
				f"[ENVIRONMENT]\n"
				f"mode: {getattr(self, 'mode', 'act')}\n"
				f"last_outward: {last_outward_message or 'none'}\n"
				f"last_sleep_summary: {last_sleep_summary or 'none'}\n"
				f"recent_messages:\n{messages_block}\n"
				f"[/ENVIRONMENT]"
			)

		def handle_action(
			self,
			target: str = "",
			command: str = "",
			reason: str = "",
			task: str = "",
			iteration: int = 0,
			max_iterations: int = 0,
			active_nodes=None,
			unresolved_items=None,
			sleep_memory_buffer=None,
			last_outward_message: str = "",
			last_sleep_summary: str = "",
			last_metrics: Dict[str, object] = None,
			persistent_memory: Dict[str, object] = None,
			timeout: Optional[int] = None,
		) -> Dict[str, object]:
			"""Execute a world action. WSL commands run directly; everything else goes via FileBridge."""
			# ── WSL execution ──
			if target == "execute_wsl" and command.strip():
				return self._execute_wsl_command(command.strip(), timeout_override=timeout)

			# ── Write file to WSL (avoids shell quoting) ──
			if target == "write_file" and command.strip():
				return self._write_wsl_file(command.strip())

			# ── Long-running background jobs (survive sleep) ──
			if target in ("job_start", "start_job") and command.strip():
				return self._job_start(command.strip())
			if target in ("job_status", "job_check", "jobs"):
				return self._job_status(command.strip())
			if target in ("job_stop", "stop_job") and command.strip():
				return self._job_stop(command.strip())

			# ── FileBridge fallback ──
			payload = {
				"target": target,
				"command": command,
				"reason": reason,
				"task": task,
				"iteration": iteration,
			}
			try:
				self.bridge.send_command(payload, wait_for_response=False)
				return {
					"target": target,
					"status": "sent",
					"executed": True,
					"intent": f"filebridge:{target}",
					"result": "command_written",
					"summary": f"filebridge command {target} written",
				}
			except Exception as exc:
				return {
					"target": target,
					"status": "failed",
					"executed": False,
					"intent": f"filebridge:{target}",
					"result": str(exc),
					"summary": "filebridge write failed",
				}

		def _execute_wsl_command(self, command: str, timeout_override: Optional[int] = None) -> Dict[str, object]:
			"""Execute a command inside WSL and return stdout, stderr, exit code.

			timeout_override — agent-requested TIMEOUT from the ACTION block,
			capped at WSL_MAX_TIMEOUT. Anything longer belongs in a job.
			"""
			from backend.config import WSL_DEFAULT_DISTRO, WSL_DEFAULT_USER, WSL_DEFAULT_TIMEOUT, WSL_MAX_TIMEOUT

			distro = WSL_DEFAULT_DISTRO
			user = WSL_DEFAULT_USER
			timeout = WSL_DEFAULT_TIMEOUT
			if timeout_override:
				try:
					timeout = max(5, min(int(timeout_override), WSL_MAX_TIMEOUT))
				except (TypeError, ValueError):
					pass

			contact_target = _detect_contact_target(command)

			try:
				result = subprocess.run(
					["wsl.exe", "-d", distro, "-u", user, "bash", "--noprofile", "--norc", "-c", command],
					capture_output=True,
					text=True,
					encoding="utf-8",
					errors="replace",
					timeout=timeout,
				)
				stdout = result.stdout.strip() or "(no output)"
				stderr = result.stderr.strip()
				exit_code = result.returncode
				external_contact = _resolve_external_contact(contact_target, stdout, stderr)

				status = "done" if exit_code == 0 else "failed"
				# Give the agent meaningful context — 2000 chars covers typical output
				output_preview = stdout[:2000]
				summary = f"WSL: exit={exit_code}\n{output_preview}"
				if len(stdout) > 2000:
					summary += f"\n... (truncated, {len(stdout)} chars total)"
				if stderr:
					summary += f"\nstderr: {stderr[:200]}"

				return {
					"target": "execute_wsl",
					"status": status,
					"executed": True,
					"intent": f"wsl: {command[:100]}",
					"result": stdout,
					"stderr": stderr,
					"exit_code": exit_code,
					"external_contact": external_contact,
					"summary": summary,
				}
			except subprocess.TimeoutExpired:
				return {
					"target": "execute_wsl",
					"status": "timeout",
					"executed": True,
					"intent": f"wsl: {command[:100]}",
					"result": f"Command timed out after {timeout}s",
					"stderr": "",
					"exit_code": -1,
					"external_contact": {**contact_target, "reached": False},
					"summary": f"WSL command timed out after {timeout}s",
				}
			except FileNotFoundError:
				return {
					"target": "execute_wsl",
					"status": "unavailable",
					"executed": False,
					"intent": f"wsl: {command[:100]}",
					"result": "wsl.exe not found — is WSL installed?",
					"stderr": "",
					"exit_code": -1,
					"external_contact": {**contact_target, "reached": False},
					"summary": "WSL unavailable: wsl.exe not found",
				}
			except Exception as exc:
				return {
					"target": "execute_wsl",
					"status": "failed",
					"executed": False,
					"intent": f"wsl: {command[:100]}",
					"result": str(exc),
					"stderr": str(exc),
					"exit_code": -1,
					"external_contact": {**contact_target, "reached": False},
					"summary": f"WSL execution error: {exc}",
				}

		def set_command_complete_callback(self, cb):
			# FileBridge does not run async commands, but keep attribute for compatibility.
			setattr(self, "_command_complete_callback", cb)

		def _write_wsl_file(self, command: str) -> Dict[str, object]:
			"""Write a file to WSL filesystem. Command format: '<path> <content>'
			PATH FIRST, then content. System auto-encodes for safe WSL transport."""
			import base64
			parts = command.strip().split(maxsplit=1)  # path FIRST
			if len(parts) != 2:
				return {"target": "write_file", "status": "failed", "executed": False,
				        "summary": "write_file: need '<path> <content>' (path first!)", "result": ""}
			path, content = parts
			# Always base64-encode for safe transport through WSL/bash
			# The agent sends raw text — we encode it here
			b64_content = base64.b64encode(content.encode('utf-8')).decode('ascii')
			from backend.config import WSL_DEFAULT_DISTRO, WSL_DEFAULT_USER, WSL_DEFAULT_TIMEOUT
			try:
				result = subprocess.run(
					["wsl.exe", "-d", WSL_DEFAULT_DISTRO, "-u", WSL_DEFAULT_USER,
					 "python3", "/home/morion/.local/bin/wf.py", b64_content, path],
					capture_output=True, text=True, encoding="utf-8", errors="replace",
					timeout=WSL_DEFAULT_TIMEOUT,
				)
				return {
					"target": "write_file", "status": "done" if result.returncode == 0 else "failed",
					"executed": True, "result": result.stdout.strip(),
					"exit_code": result.returncode, "stderr": result.stderr.strip(),
					"summary": result.stdout.strip() or f"write_file: exit={result.returncode}",
				}
			except Exception as exc:
				return {"target": "write_file", "status": "failed", "executed": False,
				        "summary": f"write_file error: {exc}", "result": str(exc), "stderr": str(exc)}

		# ── Background jobs ─────────────────────────────────────────────────
		# Each job holds an ATTACHED wsl.exe process owned by the backend.
		# That attachment is the whole trick: the WSL VM stays alive while at
		# least one session is attached, so the job survives agent sleeps and
		# idle gaps that kill plain nohup children. Jobs die with the backend.

		def _job_start(self, command: str) -> Dict[str, object]:
			"""command: '<name> <shell command>'. Name first, like write_file."""
			import re as _re
			import shlex
			from backend.config import WSL_DEFAULT_DISTRO, WSL_DEFAULT_USER

			# Agents sometimes wrap the whole command in quotes — strip them
			# (battle evidence: job_start "'funding_monitor python3 ...'" failed)
			command = command.strip().strip("'\"")
			parts = command.split(maxsplit=1)
			if len(parts) != 2:
				return {"target": "job_start", "status": "failed", "executed": False,
				        "result": "", "summary": "job_start: need '<name> <shell command>' (name first)"}
			name, cmd = parts[0].strip().strip("'\""), parts[1].strip()
			if not _re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", name):
				return {"target": "job_start", "status": "failed", "executed": False,
				        "result": "", "summary": f"job_start: bad name '{name}' (use letters/digits/_/-)"}
			existing = self._jobs.get(name)
			if existing is not None and existing.poll() is None:
				return {"target": "job_start", "status": "failed", "executed": False,
				        "result": "", "summary": f"job '{name}' is already running — job_stop it first or pick another name"}

			user = WSL_DEFAULT_USER
			log_path = f"/home/{user}/jobs/{name}.log"
			script = (
				f"mkdir -p /home/{user}/jobs && "
				f"exec bash -c {shlex.quote(cmd)} > {shlex.quote(log_path)} 2>&1"
			)
			try:
				proc = subprocess.Popen(
					["wsl.exe", "-d", WSL_DEFAULT_DISTRO, "-u", user,
					 "bash", "--noprofile", "--norc", "-c", script],
					stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
					creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
				)
			except Exception as exc:
				return {"target": "job_start", "status": "failed", "executed": False,
				        "result": str(exc), "summary": f"job_start error: {exc}"}
			self._jobs[name] = proc
			return {
				"target": "job_start", "status": "done", "executed": True,
				"result": f"job '{name}' running; log: {log_path}",
				"summary": (f"job '{name}' started in background — it SURVIVES sleep. "
				            f"Output → {log_path}. Check later with job_status."),
			}

		def _job_status(self, name: str = "") -> Dict[str, object]:
			names = [name] if name.strip() else sorted(self._jobs)
			if not names:
				return {"target": "job_status", "status": "done", "executed": True,
				        "result": "no jobs", "summary": "no background jobs have been started"}
			from backend.config import WSL_DEFAULT_USER
			lines = []
			for job_name in names:
				proc = self._jobs.get(job_name)
				if proc is None:
					lines.append(f"{job_name}: unknown job")
					continue
				alive = proc.poll() is None
				log_path = f"/home/{WSL_DEFAULT_USER}/jobs/{job_name}.log"
				tail = self._execute_wsl_command(
					f"tail -c 700 {log_path} 2>/dev/null || echo '(no log yet)'",
					timeout_override=15,
				)
				lines.append(
					f"{job_name}: {'RUNNING' if alive else f'FINISHED (exit={proc.returncode})'}\n"
					f"  log tail: {str(tail.get('result', ''))[:700]}"
				)
			report = "\n".join(lines)
			return {"target": "job_status", "status": "done", "executed": True,
			        "result": report, "summary": report[:900]}

		def _job_stop(self, name: str) -> Dict[str, object]:
			proc = self._jobs.get(name.strip())
			if proc is None:
				return {"target": "job_stop", "status": "failed", "executed": False,
				        "result": "", "summary": f"job_stop: no job named '{name}'"}
			if proc.poll() is None:
				try:
					proc.terminate()
					try:
						proc.wait(timeout=5)
					except subprocess.TimeoutExpired:
						proc.kill()
				except Exception:
					pass
			del self._jobs[name.strip()]
			return {"target": "job_stop", "status": "done", "executed": True,
			        "result": f"job '{name}' stopped", "summary": f"job '{name}' stopped and removed"}

		def set_command_update_callback(self, cb):
			setattr(self, "_command_update_callback", cb)

		def send_message(self, text: str, via_cli: bool = True, chat_id: Optional[int] = None) -> bool:
			# For file bridge, treat send_message as sending a command into OpenClaw.
			try:
				payload = {"command": "message", "text": text}
				self.bridge.send_command(payload)
				return True
			except Exception:
				return False

	EnvironmentWorld = FileBridgeEnvironment

else:
	# default: telegram
	from backend.telegram_environment import TelegramGatewayEnvironment as EnvironmentWorld

__all__ = ["EnvironmentWorld"]