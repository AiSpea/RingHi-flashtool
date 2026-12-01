"""Unit tests for automatic Windows sleep guard and USB selective suspend handling."""

from ringhi import power


def test_sleep_guard_acquires_and_releases_once():
    calls = []
    guard = power.SleepGuard(setter=lambda flags: calls.append(flags) or flags)
    guard.acquire()
    guard.acquire()
    assert calls == [power.ES_CONTINUOUS | power.ES_SYSTEM_REQUIRED]
    guard.release()
    guard.release()
    assert calls == [power.ES_CONTINUOUS | power.ES_SYSTEM_REQUIRED, power.ES_CONTINUOUS]


def test_sleep_guard_tolerates_os_error():
    def fail(flags):
        raise OSError("denied")

    guard = power.SleepGuard(setter=fail)
    guard.acquire()
    assert not guard.active
    guard.release()


def test_disable_usb_selective_suspend_invokes_expected_powercfg_commands():
    ran = []

    def runner(cmd):
        ran.append(cmd)
        return 0

    assert power.disable_usb_selective_suspend(runner=runner) is True
    assert len(ran) == 3
    assert ran[0][1:] == [
        "/setacvalueindex",
        "SCHEME_CURRENT",
        power.USB_SUBGROUP_GUID,
        power.USB_SELECTIVE_SUSPEND_GUID,
        "0",
    ]
    assert ran[1][1:] == [
        "/setdcvalueindex",
        "SCHEME_CURRENT",
        power.USB_SUBGROUP_GUID,
        power.USB_SELECTIVE_SUSPEND_GUID,
        "0",
    ]
    assert ran[2][1:] == ["/setactive", "SCHEME_CURRENT"]


def test_disable_usb_selective_suspend_never_raises_on_permission_failure():
    assert power.disable_usb_selective_suspend(runner=lambda cmd: 5) is False

    def boom(cmd):
        raise OSError("missing powercfg")

    assert power.disable_usb_selective_suspend(runner=boom) is False


def test_ensure_usb_power_ready_async_runs_in_background():
    seen = []
    t = power.ensure_usb_power_ready_async(runner=lambda cmd: seen.append(cmd) or 0)
    assert t is not None
    t.join(timeout=5)
    assert len(seen) == 3
