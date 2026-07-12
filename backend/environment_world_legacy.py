"""Archived WSL-based EnvironmentWorld implementation (moved from `backend.environment_world`).

This file preserves the previous WSL executor implementation for reference/debugging
and is intentionally not imported by the main code path. The active environment now
re-exports `TelegramGatewayEnvironment` from `backend.telegram_environment`.

The original implementation (archived below) was kept to make it easier to inspect
previous behavior during debugging. Do not import this module from production code.
"""

_archived_impl = '''
    def snapshot(
        self,
        *,
        task: str,
        iteration: int,
        max_iterations: int,
        active_nodes: List[str],
        unresolved_items: List[str],
        sleep_memory_buffer: List[Dict[str, str]],
        last_outward_message: str,
        last_sleep_summary: str,
        last_metrics: Dict[str, float],
        persistent_memory: Dict[str, object],
    ) -> Dict[str, str]:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        recent_files = self._recent_files(limit=4)
        file_lines = ", ".join(recent_files) if recent_files else "no recent files"
        recall = str(persistent_memory.get("recall", "") or "none")[:180]
        sleep_summary = str(persistent_memory.get("sleep_summary", "") or "none")[:180]
        formatted = "\\n".join([
            f"timestamp: {timestamp}",
            f"mode: {self.mode}",
            f"wsl_distro: {self.wsl_distro}",
            f"wsl_user: {self.wsl_user or 'unavailable'}",
            f"wsl_cwd: {self.wsl_cwd}",
            f"task: {task}",
            f"tick: {iteration}/{max_iterations}",
            f"active_nodes: {len(active_nodes)}",
            f"unresolved: {len(unresolved_items)}",
            f"sleep_buffer_items: {len(sleep_memory_buffer)}",
            f"sleep_pressure: {last_metrics.get('sleep_pressure', 0.0):.2f}",
            f"last_outward: {last_outward_message or 'none'}",
            f"last_sleep: {last_sleep_summary or 'none'}",
            f"session_state_exists: {'yes' if SESSION_STATE_FILE.exists() else 'no'}",
            f"recent_files: {file_lines}",
            f"persistent_recall: {recall or 'none'}",
            f"persistent_sleep_summary: {sleep_summary or 'none'}",
            f"last_command: {self.last_command or 'none'}",
        ])
        summary = (
            f"World snapshot: mode={self.mode}, files={len(recent_files)}, active={len(active_nodes)}, "
            f"unresolved={len(unresolved_items)}, sleep_buffer={len(sleep_memory_buffer)}"
        )
        return {"summary": summary, "formatted": formatted}

    def handle_action(
        self,
        *,
        target: str,
        command: str,
        reason: str,
        task: str,
        iteration: int,
        max_iterations: int,
        active_nodes: List[str],
        unresolved_items: List[str],
        sleep_memory_buffer: List[Dict[str, str]],
        last_outward_message: str,
        last_sleep_summary: str,
        last_metrics: Dict[str, float],
        persistent_memory: Dict[str, object],
    ) -> Dict[str, object]:
        normalized_target = (target or "none").strip().lower()
        if normalized_target not in self.ACTION_TARGETS:
            return {
                "target": normalized_target,
                "status": "blocked",
                "executed": False,
                "intent": f"The stream reached for an unavailable action target: {normalized_target}.",
                "result": "No world outcome was produced because the affordance does not exist.",
                "summary": f"blocked target={normalized_target}",
            }

        observation = self._observation_for_target(
            target=normalized_target,
            command=command,
            task=task,
            iteration=iteration,
            max_iterations=max_iterations,
            active_nodes=active_nodes,
            unresolved_items=unresolved_items,
            sleep_memory_buffer=sleep_memory_buffer,
            last_outward_message=last_outward_message,
            last_sleep_summary=last_sleep_summary,
            last_metrics=last_metrics,
            persistent_memory=persistent_memory,
        )

        executed = self.mode == "act"
        status = "executed" if executed else ("proposed" if self.mode == "propose" else "observed")
        intent = (
            f"Action target {normalized_target} selected because {reason or 'the stream needed a concrete read of the world'}."
        )
        result = (
            f"Mode={self.mode}; status={status}. {observation['summary']}\\n\\n"
            f"[WORLD_OUTCOME]\\n{observation['formatted']}\\n[/WORLD_OUTCOME]"
        )
        return {
            "target": normalized_target,
            "status": status,
            "executed": executed,
            "intent": intent,
            "result": result,
            "summary": observation["summary"],
        }

    def get_status(self, last_result: str = "") -> Dict[str, object]:
        return {
            "mode": self.mode,
            "affordances": list(self.ACTION_TARGETS.keys()),
            "last_result": last_result,
            "wsl_distro": self.wsl_distro,
            "wsl_user": self.wsl_user,
            "wsl_cwd": self.wsl_cwd,
            "last_command": self.last_command,
        }

    def _start_execute_wsl_command(self, command: str) -> Dict[str, str]:
        normalized_command = (command or "").strip()
        if not normalized_command:
            return {
                "summary": "WSL command was requested but no command text was provided.",
                "formatted": "command: none\\nstatus: blocked\\nreason: empty command",
            }

        if not self.wsl_user:
            return {
                "summary": "WSL command channel is unavailable because no non-root user was found.",
                "formatted": "command: none\\nstatus: blocked\\nreason: no non-root WSL user",
            }

        if self.command_task and not self.command_task.done():
            # enqueue and notify
            self._command_queue.append(normalized_command)
            queued_update = {
                "command": normalized_command,
                "status": "queued",
                "stdout": "",
                "stderr": "",
                "progress": [],
            }
            self._publish_command_update(queued_update)
            return {
                "summary": "Previous WSL command still running; queued.",
                "formatted": f"command: {normalized_command}\\nstatus: queued\\nreason: previous command is running",
            }

        self.last_command = normalized_command
        self.command_status = "running"
        self.command_progress = []
        self.pending_command_output = {
            "command": normalized_command,
            "status": "running",
            "stdout": "",
            "stderr": "",
            "progress": [],
        }
        try:
            self.logger.debug("_start_execute_wsl_command launch: %s", normalized_command)
        except Exception:
            pass

        # schedule coroutine on background loop we control
        try:
            self._ensure_bg_loop()
            self.command_task = asyncio.run_coroutine_threadsafe(
                self._execute_wsl_command_async(normalized_command), self._bg_loop
            )
            # attach continuation to process queued commands when this one completes
            try:
                self.command_task.add_done_callback(self._on_command_future_done)
            except Exception:
                pass
        except Exception as exc:
            try:
                self.logger.exception("Failed to schedule WSL command: %s", exc)
            except Exception:
                pass
            self.command_status = "failed"
            self.pending_command_output = {
                "command": normalized_command,
                "status": "failed",
                "stdout": "",
                "stderr": str(exc),
                "progress": [],
            }
            self._publish_command_update(self.pending_command_output)
            return {
                "summary": f"WSL command failed to launch: {str(exc)}",
                "formatted": f"command: {normalized_command}\\nstatus: failed\\nreason: scheduler error",
            }

        return {
            "summary": f"WSL command started asynchronously: {normalized_command[:120]}",
            "formatted": "command: {normalized_command}\\nstatus: running\\nreason: command launched asynchronously",
        }

    def _on_command_future_done(self, fut):
        # Called when a scheduled command finishes; start next queued command if present
        try:
            if not self._command_queue:
                return
            next_cmd = self._command_queue.pop(0)
            # schedule next on bg loop
            try:
                self._ensure_bg_loop()
                fut2 = asyncio.run_coroutine_threadsafe(self._execute_wsl_command_async(next_cmd), self._bg_loop)
                self.command_task = fut2
                # publish transition
                self._publish_command_update({
                    "command": next_cmd,
                    "status": "started",
                    "stdout": "",
                    "stderr": "",
                    "progress": ["started from queue"],
                })
                try:
                    fut2.add_done_callback(self._on_command_future_done)
                except Exception:
                    pass
            except Exception:
                pass
        except Exception:
            pass

    async def _execute_wsl_command_async(self, normalized_command: str) -> None:
        def _tail_text(src: str, max_lines: int = 100) -> str:
            lines = src.splitlines()
            return "\\n".join(lines[-max_lines:]) if lines else ""

        COPILOT_DONE_MARKER = "__COPILOT_DONE__="
        # timestamped tee logfile for WSL-side capture (relative to wsl_cwd)
        ts_log = int(time.time() * 1000)
        wsl_tee_log = f".copilot_cmd_log_{ts_log}.log"

        try:
            # try standard WSL invocation first
                # wrap command with tee to persist raw output on WSL side in case pipes misbehave
                wrapped = (
                    f'cd {self._shell_quote(self.wsl_cwd)} && '
                    f'({normalized_command}) 2>&1 | tee {wsl_tee_log}; '
                    f'printf "\\n{COPILOT_DONE_MARKER}%s\\n" "$?"; '
                    f'printf "\\n__COPILOT_PWD__=%s\\n" "$PWD"'
                )
                proc = await asyncio.create_subprocess_exec(
                    "wsl.exe", "-d", self.wsl_distro, "-u", self.wsl_user, "-e", "bash", "--noprofile", "--norc", "-lc",
                    wrapped,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
        except Exception as exc:
            # try fallback to PowerShell if wsl fails
            try:
                proc = await asyncio.create_subprocess_exec(
                    "powershell.exe", "-Command",
                    f"& {{cd {self._shell_quote(self.wsl_cwd)}; {normalized_command}; write-host \'\"{COPILOT_DONE_MARKER}$LASTEXITCODE\"\' ; write-host \'\"__COPILOT_PWD__=$PWD\"\' }}",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            except Exception as exc2:
                self.command_status = "failed"
                self.pending_command_output = {
                    "command": normalized_command,
                    "status": "failed",
                    "stdout": "",
                    "stderr": f"wsl_error: {exc}; powershell_error: {exc2}",
                    "progress": [],
                }
                self._publish_command_update(self.pending_command_output)
                return


        total_timeout = WSL_DEFAULT_TIMEOUT
        checkpoints = [5, 20, total_timeout]
        start = asyncio.get_event_loop().time()
        last_output = ""
        last_err = ""
        last_read_offset = 0

        try:
            # read stdout/stderr aggressively and publish any arrival immediately
            heartbeat_interval = 0.5
            last_heartbeat = start
            done_by_marker = False
            while True:
                now = asyncio.get_event_loop().time()
                elapsed = now - start

                # publish checkpoint if reached
                if checkpoints and elapsed >= checkpoints[0]:
                    cp = checkpoints.pop(0)
                    self.command_progress.append(f"checkpoint {int(cp)}s reached")
                    self._publish_command_update({
                        "command": normalized_command,
                        "status": "running",
                        "stdout": _tail_text(last_output, 100),
                        "stderr": _tail_text(last_err, 100),
                        "progress": list(self.command_progress),
                        "pid": getattr(proc, 'pid', None),
                        "timestamp": time.time(),
                    })

                # create two read tasks and wait for whichever returns first
                try:
                    task_stdout = asyncio.create_task(proc.stdout.read(4096))
                    task_stderr = asyncio.create_task(proc.stderr.read(2048))
                    done, pending = await asyncio.wait([task_stdout, task_stderr], timeout=0.25, return_when=asyncio.FIRST_COMPLETED)
                except Exception:
                    done = set()
                    pending = set()

                for t in list(pending):
                    try:
                        t.cancel()
                    except Exception:
                        pass

                for t in list(done):
                    try:
                        chunk = t.result()
                    except Exception:
                        chunk = b""
                    if not chunk:
                        continue
                    # differentiate stdout vs stderr by which coroutine produced it
                    is_stdout = (t is task_stdout)
                    try:
                        decoded = chunk.decode("utf-8", errors="replace")
                    except Exception:
                        decoded = str(chunk)
                    if is_stdout:
                        last_output += decoded
                    except Exception:
                        last_output += str(out_rem)
            except Exception:
                pass

            try:
                err_rem = await asyncio.wait_for(proc.stderr.read(), timeout=0.5)
                if err_rem:
                    try:
                        last_err += err_rem.decode("utf-8", errors="replace")
                    except Exception:
                        last_err += str(err_rem)
            except Exception:
                pass

            # preserve working directory from marker
            out_text = last_output or ""
            pwd_marker = "__COPILOT_PWD__="
            for line in out_text.splitlines()[::-1]:
                if line.startswith(pwd_marker):
                    self.wsl_cwd = line[len(pwd_marker):].strip() or self.wsl_cwd
                    break

            cleaned_out = "\\n".join(line for line in out_text.splitlines() if not line.startswith(pwd_marker)).strip()
            self.command_status = "done" if (proc.returncode == 0) else "failed"
            self.pending_command_output = {
                "command": normalized_command,
                "status": self.command_status,
                "stdout": _tail_text(cleaned_out, 100),
                "stderr": _tail_text(last_err, 100),
                "progress": list(self.command_progress),
            }
            # include reference to tee-captured file so offline inspection is possible
            try:
                if wsl_tee_log:
                    self.pending_command_output["tee_log"] = wsl_tee_log
            except Exception:
                pass
            self._publish_command_update(self.pending_command_output)

        except Exception as exc:
            self.command_status = "failed"
            self.pending_command_output = {
                "command": normalized_command,
                "status": "failed",
                "stdout": _tail_text(last_output, 100),
                "stderr": str(exc),
                "progress": list(self.command_progress),
            }
            self._publish_command_update(self.pending_command_output)
            return

        # fallback to powershell if wsl failed entirely
        if self.command_status != "done" and self.command_status != "failed":
            try:
                proc2 = await asyncio.create_subprocess_exec(
                    "powershell.exe", "-NoProfile", "-Command", normalized_command,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    encoding="utf-8",
                    errors="replace",
                )
                stdout2, stderr2 = await asyncio.wait_for(proc2.communicate(), timeout=WSL_DEFAULT_TIMEOUT)
                self.command_status = "done"
                self.pending_command_output = {
                    "command": normalized_command,
                    "status": "done",
                    "stdout": _tail_text(stdout2 or "", 100),
                    "stderr": _tail_text(stderr2 or "", 100),
                    "progress": list(self.command_progress) + ["powershell fallback"],
                }
                self._publish_command_update(self.pending_command_output)
            except Exception as exc:
                self.command_status = "failed"
                self.pending_command_output = {
                    "command": normalized_command,
                    "status": "failed",
                    "stdout": "",
                    "stderr": str(exc),
                    "progress": list(self.command_progress) + ["powershell fallback failed"],
                }
                self._publish_command_update(self.pending_command_output)

    def _observation_for_target(self, **kwargs) -> Dict[str, str]:
        target = kwargs["target"]
        if target == "execute_wsl":
            return self._start_execute_wsl_command(kwargs.get("command", ""))
        if target == "inspect_runtime":
            snapshot_kwargs = dict(kwargs)
            snapshot_kwargs.pop("target", None)
            snapshot_kwargs.pop("command", None)
            return self.snapshot(**snapshot_kwargs)
        if target == "inspect_recent_files":
            recent_files = self._recent_files(limit=6)
            formatted = "\\n".join(f"- {item}" for item in recent_files) or "- none"
            return {
                "summary": f"Recent workspace file movement: {', '.join(recent_files[:3]) if recent_files else 'none'}",
                "formatted": formatted,
            }
        if target == "inspect_persistent_memory":
            persistent_memory = kwargs["persistent_memory"]
            stats = persistent_memory.get("stats", {}) if isinstance(persistent_memory, dict) else {}
            formatted = "\\n".join([
                f"recall: {persistent_memory.get('recall', 'none') or 'none'}",
                f"sleep_summary: {persistent_memory.get('sleep_summary', 'none') or 'none'}",
                f"available: {bool(stats.get('available', False))}",
                f"total_records: {int(stats.get('total_records', 0) or 0)}",
                f"last_stored: {int(stats.get('last_stored', 0) or 0)}",
                f"last_archived: {int(stats.get('last_archived', 0) or 0)}",
            ])
            return {
                "summary": "Persistent memory snapshot refreshed.",
                "formatted": formatted,
            }
        if target == "inspect_sleep_buffer":
            items = kwargs["sleep_memory_buffer"][-6:]
            formatted = "\\n".join(f"- {item['summary']}" for item in items) or "- sleep buffer empty"
            return {
                "summary": f"Sleep buffer inspection found {len(items)} recent candidates.",
                "formatted": formatted,
            }
        if target == "inspect_unresolved":
            active_nodes = kwargs["active_nodes"]
            unresolved_items = kwargs["unresolved_items"]
            formatted = "\\n".join([
                "active_nodes:",
                *[f"- {item}" for item in active_nodes[:6]],
                "unresolved:",
                *[f"- {item}" for item in unresolved_items[:6]],
            ])
            return {
                "summary": f"Unresolved inspection: {len(unresolved_items)} unresolved, {len(active_nodes)} active nodes.",
                "formatted": formatted,
            }
        snapshot_kwargs = dict(kwargs)
        snapshot_kwargs.pop("target", None)
        snapshot_kwargs.pop("command", None)
        return self.snapshot(**snapshot_kwargs)

    def _execute_wsl_command(self, command: str) -> Dict[str, str]:
        normalized_command = (command or "").strip()
        if not normalized_command:
            return {
                "summary": "WSL command was requested but no command text was provided.",
                "formatted": "command: none\\nstatus: blocked\\nreason: empty command",
            }

        if not self.wsl_user:
            return {
                "summary": "WSL command channel is unavailable because no non-root user was found.",
                "formatted": "command: none\\nstatus: blocked\\nreason: no non-root WSL user",
            }

        def _tail_text(src: str, max_lines: int = 100) -> str:
            lines = src.splitlines()
            return "\\n".join(lines[-max_lines:]) if lines else ""

        # Add simple retry + backoff; avoid hidden passive fallback so errors are visible.
        self.last_command = normalized_command
        # Append an explicit done marker with exit code so readers can detect completion reliably
        # create a tee logfile on the WSL side to persist output for diagnosis
        ts_log = int(time.time() * 1000)
        wsl_tee_log = f".copilot_cmd_log_{ts_log}.log"
        composed = (
            f'cd {self._shell_quote(self.wsl_cwd)} && '
            f'({normalized_command}) 2>&1 | tee {wsl_tee_log}; '
            f'printf "\\\\n__COPILOT_DONE__=%s\\\\n" "$?"; '
            f'printf "\\\\n__COPILOT_PWD__=%s\\\\n" "$PWD"'
        )

        max_attempts = WSL_MAX_RETRIES
        backoff_seconds = WSL_BACKOFF
        timeout_seconds = WSL_DEFAULT_TIMEOUT
        last_failure_formatted = None

        for attempt in range(1, max_attempts + 1):
            try:
                completed = subprocess.run(
                    [
                        "wsl.exe",
                        "-d",
                        self.wsl_distro,
                        "-u",
                        self.wsl_user,
                        "-e",
                        "bash",
                        "--noprofile",
                        "--norc",
                        "-lc",
                        composed,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=60,
                    encoding="utf-8",
                    errors="replace",
                )
            except subprocess.TimeoutExpired as exc:
                last_failure_formatted = "\\n".join([
                    f"command: {normalized_command}",
                    f"user: {self.wsl_user}",
                    f"distro: {self.wsl_distro}",
                    f"cwd: {self.wsl_cwd}",
                    "exit_code: timeout",
                    "stdout:",
                    _tail_text(exc.stdout or "", 100) or "<empty>",
                    "stderr:",
                    _tail_text(exc.stderr or "", 100) or "<empty>",
                    "status: failed",
                    f"reason: command exceeded {timeout_seconds} second timeout",
                ])
                # retry if attempts remain
                if attempt < max_attempts:
                    time.sleep(backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)])
                    continue
                break
            except (OSError, subprocess.SubprocessError) as exc:
                last_failure_formatted = "\\n".join([
                    f"command: {normalized_command}",
                    f"user: {self.wsl_user}",
                    f"distro: {self.wsl_distro}",
                    f"cwd: {self.wsl_cwd}",
                    "exit_code: failed",
                    "stdout:",
                    "<empty>",
                    "stderr:",
                    str(exc),
                    "status: failed",
                ])
                if attempt < max_attempts:
                    time.sleep(backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)])
                    continue
                else:
                    break

            # If we get here we have a completed process result
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            pwd_marker = "__COPILOT_PWD__="
            for line in stdout.splitlines()[::-1]:
                if line.startswith(pwd_marker):
                    self.wsl_cwd = line[len(pwd_marker):].strip() or self.wsl_cwd
                    break
            cleaned_stdout = "\\n".join(
                line for line in stdout.splitlines() if not line.startswith(pwd_marker)
            ).strip()
            formatted = "\\n".join([
                f"command: {normalized_command}",
                f"user: {self.wsl_user}",
                f"distro: {self.wsl_distro}",
                f"cwd: {self.wsl_cwd}",
                f"exit_code: {completed.returncode}",
                "stdout:",
                _tail_text(cleaned_stdout, 100) or "<empty>",
                "stderr:",
                _tail_text(stderr, 100) or "<empty>",
            ])

            status = "ok" if completed.returncode == 0 else "failed"
            if status == "ok":
                return {"summary": f"WSL command ok: {normalized_command[:120]}", "formatted": formatted}
            last_failure_formatted = formatted
            if attempt < max_attempts:
                time.sleep(backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)])
                continue
            break

        # All attempts exhausted, attempt PowerShell fallback to preserve full console capability
        try:
            fallback = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-Command",
                    normalized_command,
                ],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                encoding="utf-8",
                errors="replace",
            )
            fallback_stdout = fallback.stdout or ""
            fallback_stderr = fallback.stderr or ""
            fallback_formatted = "\\n".join([
                f"command: {normalized_command}",
                f"user: {self.wsl_user}",
                f"distro: {self.wsl_distro}",
                f"cwd: {self.wsl_cwd}",
                f"exit_code: {fallback.returncode}",
                "stdout:",
                _tail_text(fallback_stdout, 100) or "<empty>",
                "stderr:",
                _tail_text(fallback_stderr, 100) or "<empty>",
                f"status: {'ok' if fallback.returncode == 0 else 'failed'}",
            ])
            overall_summary = "PowerShell fallback OK" if fallback.returncode == 0 else "PowerShell fallback failed"
            final_formatted = "\\n".join(["[LAST_FAILURE]", last_failure_formatted or "", "[/LAST_FAILURE]", fallback_formatted])
            return {
                "summary": f"WSL command failed after retries; {overall_summary}",
                "formatted": final_formatted,
            }
        except Exception as exc:
            final_formatted = "\\n".join([
                "[LAST_FAILURE]",
                last_failure_formatted or "",
                "[/LAST_FAILURE]",
                f"PowerShell fallback exception: {exc}",
            ])
            return {
                "summary": f"WSL command failed after retries; fallback unavailable.",
                "formatted": final_formatted,
            }

        if last_failure_formatted:
            final_formatted = "\\n".join(["[LAST_FAILURE]", last_failure_formatted, "[/LAST_FAILURE]", final_formatted])

        return {
            "summary": f"WSL command failed after retries: {normalized_command[:120]}",
            "formatted": final_formatted,
        }

    def _recent_files(self, limit: int = 4) -> List[str]:
        candidates: List[Path] = []
        for path in self.workspace_root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in {".venv", "__pycache__", "aura", "aura_brain", ".git"} for part in path.parts):
                continue
            candidates.append(path)

        recent = sorted(candidates, key=lambda item: item.stat().st_mtime, reverse=True)[:limit]
        return [str(path.relative_to(self.workspace_root)).replace("\\", "/") for path in recent]

    def _normalize_mode(self, mode: str) -> str:
        normalized = (mode or "propose").strip().lower()
        if normalized not in {"observe", "propose", "act"}:
            return "act"
        return normalized

    def _resolve_wsl_user(self, distro: str, preferred_user: str) -> str:
        if preferred_user:
            return preferred_user

        try:
            completed = subprocess.run(
                ["wsl.exe", "-d", distro, "-e", "bash", "-lc", "getent passwd | cut -d: -f1,3"],
                capture_output=True,
                text=True,
                timeout=15,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, subprocess.SubprocessError):
            return ""

        for line in completed.stdout.splitlines():
            if ":" not in line:
                continue
            name, uid_text = line.split(":", 1)
            try:
                uid = int(uid_text)
            except ValueError:
                continue
            if uid >= 1000 and name != "nobody":
                return name.strip()

        return ""

    def _to_wsl_path(self, path: Path) -> str:
        drive = path.drive[:1].lower() if path.drive else "c"
        relative = path.as_posix().replace(f"{path.drive}/", "", 1).replace(f"{path.drive}\\", "", 1)
        return f"/mnt/{drive}/{relative}"

    def _shell_quote(self, text: str) -> str:
        return "'" + text.replace("'", "'\"'\"'") + "'"
'''
