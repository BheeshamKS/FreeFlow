"""
Qt bridge for the automatic offline speech engine installer.

The install runs in a QThread so the UI never freezes. The controller keeps
one shared state for all settings widgets and runs pending download actions
when the engine becomes ready.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from core.engine_installer import (
    EngineInstaller,
    InstallResult,
    STATE_ERROR,
    STATE_INSTALLED,
    STATE_INSTALLING,
    STATE_NOT_INSTALLED,
)

logger = logging.getLogger("FreeFlow.EngineInstallUI")

NOT_INSTALLED_MESSAGE = (
    "Speech engine not installed. It installs automatically when you choose "
    "Offline or download a model."
)


class EngineInstallWorker(QThread):
    """Runs EngineInstaller.install off the UI thread."""

    progress = pyqtSignal(str)
    finished_result = pyqtSignal(object)

    def __init__(self, installer: EngineInstaller, parent=None):
        super().__init__(parent)
        self.installer = installer

    def run(self):
        try:
            result = self.installer.install(self.progress.emit)
        except Exception as exc:
            logger.exception("Speech engine install crashed")
            result = InstallResult(
                ok=False,
                state=STATE_ERROR,
                message="Could not install the speech engine. Try again.",
                error=str(exc),
            )
        self.finished_result.emit(result)


class EngineInstallController(QObject):
    """Shared install state for the Offline and Models UI areas."""

    state_changed = pyqtSignal(str, str, bool)  # state, message, needs_restart

    def __init__(self, installer=None, parent=None):
        super().__init__(parent)
        self._installer = installer
        self._state = STATE_NOT_INSTALLED
        self._message = NOT_INSTALLED_MESSAGE
        self._needs_restart = False
        self._pending = []
        self._worker = None
        self._check_initial()

    def _get_installer(self) -> EngineInstaller:
        if self._installer is None:
            self._installer = EngineInstaller()
        return self._installer

    def _check_initial(self):
        try:
            installed = self._get_installer().is_installed()
        except Exception:
            installed = False
        if installed:
            self._state = STATE_INSTALLED
            self._message = "Speech engine ready."

    def current_state(self):
        return self._state, self._message, self._needs_restart

    def ensure_installed(self, then=None):
        """Install the engine if needed; call ``then`` when it is ready."""
        if self._state == STATE_INSTALLED and not self._needs_restart:
            if then is not None:
                then()
            return
        if then is not None:
            self._pending.append(then)
        if self._state == STATE_INSTALLING:
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._needs_restart = False
        self._set(STATE_INSTALLING, "Installing speech engine...")
        try:
            installer = self._get_installer()
        except Exception as exc:
            self._fail("Could not install the speech engine. Try again.", str(exc))
            return
        worker = EngineInstallWorker(installer, self)
        worker.progress.connect(self._on_progress)
        worker.finished_result.connect(self._on_result)
        self._worker = worker
        worker.start()

    def retry(self):
        """Try the install again after an error."""
        if self._state == STATE_INSTALLING:
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._needs_restart = False
        self.ensure_installed()

    def _on_progress(self, message: str):
        if self._state == STATE_INSTALLING and message:
            self._message = str(message)
            self.state_changed.emit(self._state, self._message, self._needs_restart)

    def _on_result(self, result):
        worker = self._worker
        self._worker = None
        if worker is not None:
            try:
                worker.wait(200)
            except Exception:
                pass
        needs_restart = bool(getattr(result, "needs_restart", False))
        if getattr(result, "ok", False):
            # Refresh hardware detection so a newly installed GPU stack is seen
            # without restarting the app.
            try:
                from core.models import reset_hardware_cache
                reset_hardware_cache()
            except Exception:
                pass
            try:
                from ui.engine_ui import clear_cache
                clear_cache()
            except Exception:
                pass
            self._needs_restart = needs_restart
            message = str(getattr(result, "message", "") or "Speech engine ready.")
            self._set(STATE_INSTALLED, message)
            pending, self._pending = self._pending, []
            if not needs_restart:
                for callback in pending:
                    try:
                        callback()
                    except Exception as exc:
                        logger.warning("Pending action after engine install failed: %s", exc)
        else:
            self._needs_restart = needs_restart
            self._pending = []
            message = str(getattr(result, "message", "") or "Could not install the speech engine. Try again.")
            self._set(STATE_ERROR, message)

    def _fail(self, message: str, error: str = ""):
        self._needs_restart = False
        self._pending = []
        logger.warning("Speech engine install could not start: %s", error)
        self._set(STATE_ERROR, message)

    def _set(self, state: str, message: str):
        self._state = state
        self._message = message
        self.state_changed.emit(self._state, self._message, self._needs_restart)

    def wait(self, timeout_ms: int = 5000):
        worker = self._worker
        if worker is not None:
            try:
                worker.wait(timeout_ms)
            except Exception:
                pass


def restart_application():
    """Relaunch FreeFlow and quit the current process."""
    from PyQt6.QtWidgets import QApplication

    try:
        subprocess.Popen(
            [sys.executable] + list(sys.argv),
            cwd=os.getcwd(),
            env=dict(os.environ),
            start_new_session=True,
        )
    except Exception as exc:
        logger.error("Could not restart FreeFlow: %s", exc)
        return False
    app = QApplication.instance()
    if app is not None:
        app.quit()
    return True


_controller = None


def get_install_controller() -> EngineInstallController:
    global _controller
    if _controller is None:
        _controller = EngineInstallController()
    return _controller


def reset_install_controller(controller=None):
    """Replace the shared controller (used by tests)."""
    global _controller
    _controller = controller
