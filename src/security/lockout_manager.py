import logging
import threading
import time
from typing import Callable, Optional, Tuple
from src.database.database import DatabaseManager

logger = logging.getLogger("LockoutManager")

MAX_CONSECUTIVE_FAILURES = 5
LOCKOUT_DURATION_SECONDS = 30.0

class SecurityLockoutManager:
    """
    Manages security lockout logic with monotonic timing and SQLite persistence.
    Enforces maximum 5 consecutive failed authentication attempts, after which
    voice access is locked out for 30 seconds.
    Persists state to prevent restart bypass attacks.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        lockout_duration: float = LOCKOUT_DURATION_SECONDS,
        max_attempts: int = MAX_CONSECUTIVE_FAILURES,
    ):
        self.db = db_manager
        self.lockout_duration = lockout_duration
        self.max_attempts = max(1, int(max_attempts))
        self._lock = threading.RLock()

        # In-memory tracking
        self.failed_attempts = 0
        self.is_locked = False
        self.locked_until_epoch = 0.0

        # Monotonic anchor for high-precision countdown
        self._monotonic_expiry: Optional[float] = None

        # Callbacks
        self.on_lockout_activated: Optional[Callable[[float, str], None]] = None
        self.on_lockout_tick: Optional[Callable[[int], None]] = None
        self.on_lockout_expired: Optional[Callable[[], None]] = None

        # Restore from database upon startup
        self._restore_from_db()

    def _restore_from_db(self):
        """Loads persistent lockout state from SQLite to prevent restart bypass."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT failed_attempts, locked_until_epoch, lockout_reason FROM security_lockout WHERE id = 1")
            row = cursor.fetchone()
            if row:
                self.failed_attempts = row["failed_attempts"]
                self.locked_until_epoch = row["locked_until_epoch"]
                now_epoch = time.time()

                if self.locked_until_epoch > now_epoch:
                    remaining = self.locked_until_epoch - now_epoch
                    self.is_locked = True
                    self._monotonic_expiry = time.monotonic() + remaining
                    logger.warning(
                        f"RESTORED ACTIVE SECURITY LOCKOUT from database: {remaining:.1f}s remaining."
                    )
                else:
                    # Lockout expired while app was closed
                    if self.locked_until_epoch > 0:
                        logger.info("Previous lockout expired while offline. Resetting state.")
                    self.is_locked = False
                    self.locked_until_epoch = 0.0
                    self.failed_attempts = 0
                    self._save_to_db(0, 0.0, "")

    def _save_to_db(self, attempts: int, locked_until: float, reason: str = ""):
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO security_lockout (id, failed_attempts, locked_until_epoch, lockout_reason)
                    VALUES (1, ?, ?, ?)
                    """,
                    (attempts, locked_until, reason)
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Error persisting lockout state to DB: {e}")

    def get_remaining_seconds(self) -> float:
        """Returns accurate remaining seconds using monotonic time, or 0.0 if not locked."""
        with self._lock:
            if not self.is_locked:
                return 0.0

            if self._monotonic_expiry is not None:
                rem = self._monotonic_expiry - time.monotonic()
            else:
                rem = self.locked_until_epoch - time.time()

            if rem <= 0.0:
                self._clear_lockout_internal()
                return 0.0
            return rem

    def check_lockout_status(self) -> Tuple[bool, float]:
        """
        Returns (is_currently_locked, remaining_seconds).
        Automatically clears lockout if elapsed.
        """
        rem = self.get_remaining_seconds()
        return (rem > 0.0, max(0.0, rem))

    def configure(self, max_attempts: Optional[int] = None, lockout_duration: Optional[float] = None):
        with self._lock:
            if max_attempts is not None:
                self.max_attempts = max(1, int(max_attempts))
            if lockout_duration is not None:
                self.lockout_duration = max(5.0, float(lockout_duration))

    def record_auth_failure(self, reason: str) -> Tuple[bool, int, float]:
        """
        Increments failed attempt counter.
        If attempts reach max_attempts, activates lockout.
        Returns (is_locked_now, current_failures, remaining_seconds).
        """
        with self._lock:
            # If already locked, keep locked
            rem = self.get_remaining_seconds()
            if rem > 0.0:
                return True, self.failed_attempts, rem

            self.failed_attempts += 1
            logger.warning(
                f"Unauthorized authentication failure ({self.failed_attempts}/{self.max_attempts}): {reason}"
            )

            if self.failed_attempts >= self.max_attempts:
                # Trigger lockout
                self.is_locked = True
                now_epoch = time.time()
                self.locked_until_epoch = now_epoch + self.lockout_duration
                self._monotonic_expiry = time.monotonic() + self.lockout_duration

                logger.critical(
                    f"SECURITY LOCKOUT ACTIVATED: 5 consecutive failures. System locked for {self.lockout_duration}s."
                )
                self._save_to_db(self.failed_attempts, self.locked_until_epoch, reason)

                if self.on_lockout_activated:
                    self.on_lockout_activated(self.lockout_duration, reason)

                return True, self.failed_attempts, self.lockout_duration
            else:
                self._save_to_db(self.failed_attempts, 0.0, reason)
                return False, self.failed_attempts, 0.0

    def record_auth_success(self):
        """Resets failed attempt counter upon valid authentication."""
        with self._lock:
            if self.failed_attempts > 0:
                logger.info(f"Authentication success: Resetting failed attempt counter (was {self.failed_attempts}).")
                self.failed_attempts = 0
                self._save_to_db(0, 0.0, "")

    def record_failure(self, reason: str = "") -> Tuple[bool, float]:
        """
        Records an authentication failure attempt.
        Convenience wrapper around record_auth_failure returning (is_locked_now, remaining_seconds).
        """
        is_locked, _attempts, remaining = self.record_auth_failure(reason)
        return is_locked, remaining

    def record_success(self):
        """
        Records a successful authentication attempt and resets failed attempt counter.
        Convenience wrapper around record_auth_success.
        """
        self.record_auth_success()

    @property
    def is_locked_out(self) -> bool:
        """Returns True if lockout is currently active."""
        locked, _ = self.check_lockout_status()
        return locked

    def _clear_lockout_internal(self):
        """Clears lockout and resets state (must be called with lock held)."""
        was_locked = self.is_locked
        if was_locked:
            logger.info("Security lockout period expired. Restoring system access.")
        self.is_locked = False
        self.failed_attempts = 0
        self.locked_until_epoch = 0.0
        self._monotonic_expiry = None
        self._save_to_db(0, 0.0, "")

        if was_locked and self.on_lockout_expired:
            self.on_lockout_expired()

    def manual_reset_lockout(self):
        """Admin override to reset lockout."""
        with self._lock:
            self._clear_lockout_internal()
