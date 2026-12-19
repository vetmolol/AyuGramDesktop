"""Line-oriented JSON worker for AyuGram's plugin host."""

import contextlib
import argparse
import json
import sys
import threading
from pathlib import Path

from metadata import inspect_source
from runtime import PluginRuntime
from registry import PluginRegistry


def dispatch(runtime, request, registry=None):
    operation = request["op"]
    if operation == "set_selected_account":
        return runtime.set_selected_account(request.get("account"))
    if operation == "set_account_context":
        return runtime.set_account_context(request["account"], request["context"])
    if operation == "set_media_playback_context":
        return runtime.set_media_playback_context(
            request["account"], request["context"])
    if operation == "ui_callback":
        from android_utils import dispatch_ui_callback
        return dispatch_ui_callback(request["callback_id"])
    if operation == "notification_event":
        return runtime.dispatch_notification(request["name"],
            request.get("account"), request.get("args", []),
            request.get("global", False))
    if operation == "connection_state_changed":
        return runtime.dispatch_connection_state(
            request["account"], request["state"])
    if operation in {"register", "update", "enable", "disable", "list", "restore", "save_setting"}:
        if registry is None:
            raise RuntimeError("Plugin registry was not configured")
        if operation == "register":
            plugin_id = inspect_source(Path(request["path"])).metadata.get("id")
            if runtime.is_loaded(plugin_id):
                raise ValueError("Disable the running plugin before registering it again")
            return registry.register(request["path"])
        if operation == "update":
            plugin_id = inspect_source(Path(request["path"])).metadata.get("id")
            if runtime.is_loaded(plugin_id):
                raise ValueError("Disable the running plugin before updating it")
            return registry.update(request["path"])
        if operation == "enable":
            registry.enable(request["id"], runtime)
            return None
        if operation == "disable":
            registry.disable(request["id"], runtime)
            return None
        if operation == "list":
            registry.refresh_compatibility_warnings()
            return registry.entries
        if operation == "restore":
            return registry.restore(runtime)
        return registry.set_setting(request["id"], request["key"],
            request["value"], runtime, request.get("settings_path"))
    if operation == "settings" and registry is not None:
        return registry.settings(request["id"], runtime)
    if operation == "settings_sub_fragment" and registry is not None:
        return registry.settings_sub_fragment(request["id"],
            request["path"], runtime)
    if operation == "inspect":
        return inspect_source(Path(request["path"])).as_dict()
    if operation == "load":
        return runtime.load(Path(request["path"]), request.get("settings")).as_dict()
    if operation == "unload":
        runtime.unload(request["id"])
        return None
    if operation == "dispatch_back_pressed":
        return runtime.dispatch_back_pressed(request["id"])
    if operation == "settings":
        return runtime.settings(request["id"])
    if operation == "settings_sub_fragment":
        return runtime.settings_sub_fragment(request["id"], request["path"])
    if operation == "set_setting":
        return runtime.set_setting(request["id"], request["key"],
            request["value"], request.get("settings_path"))
    if operation == "invoke_setting_action":
        args = (request["id"], request["row_index"])
        settings_path = request.get("settings_path")
        if registry is not None:
            return registry.invoke_setting_action(*args, runtime,
                request.get("long_press", False), settings_path)
        return runtime.invoke_setting_action(*args,
            request.get("long_press", False), settings_path)
    if operation == "custom_setting_view_action":
        args = (request["id"], request["row_index"],
            request.get("view_path", []), request["action"],
            request.get("value"))
        settings_path = request.get("settings_path")
        if registry is not None:
            return registry.invoke_custom_setting_view_action(*args,
                runtime, settings_path)
        return runtime.invoke_custom_setting_view_action(*args,
            settings_path)
    if operation == "pill_stack":
        return runtime.pill_stack()
    if operation == "set_pill_layout":
        return runtime.set_pill_layout(request.get("active", []),
            request.get("hidden", []))
    if operation == "invoke_pill":
        return runtime.invoke_pill(request["pill_id"],
            request.get("action", "click"))
    if operation == "invoke_pill_view_action":
        return runtime.invoke_pill_view_action(request["pill_id"],
            request["view_id"], request["action"], request.get("value"))
    if operation == "alert_dialog_action":
        from ui.alert import dispatch_action
        return dispatch_action(request["dialog_id"], request["which"])
    if operation == "alert_dialog_view_action":
        from ui.alert import dispatch_view_action
        return dispatch_view_action(request["dialog_id"], request["view_id"],
            request.get("value"), request.get("action"))
    if operation == "alert_dialog_closed":
        from ui.alert import dispatch_closed
        return dispatch_closed(request["dialog_id"], request.get("cancelled", False),
            request.get("back", False))
    if operation == "send_message":
        return runtime.send_message(request["account"], request["message"],
            request.get("peer_context"))
    if operation == "prepare_media_paths":
        return runtime.prepare_media_paths(request["paths"],
            request.get("method", "prepareSendingMedia"), request.get("account"))
    if operation == "open_browser_url":
        return runtime.open_browser_url(request["url"])
    if operation == "request_result":
        from client_utils import dispatch_request_result
        # request_id belongs to the worker's JSON IPC envelope. The host's
        # Telegram request callback has its own id and must not be conflated
        # with that per-worker sequence number.
        rpc_request_id = request.get("rpc_request_id", request.get("request_id"))
        return dispatch_request_result(rpc_request_id,
            request.get("response"), request.get("error"))
    if operation == "cancel_request":
        from client_utils import cancel_request_callback
        return {"cancelled": cancel_request_callback(request["request_id"])}
    if operation == "menu_items":
        return runtime.menu_items(request.get("menu_type"), request.get("context", {}))
    if operation == "invoke_menu_item":
        return runtime.invoke_menu_item(request["plugin_id"], request["item_id"],
            request.get("context", {}), request.get("long_press", False))
    if operation == "open_file":
        return runtime.open_file(request["path"], request.get("place", "unknown"),
            request.get("context", {}))
    if operation == "has_intent_handlers":
        return runtime.has_intent_handlers()
    if operation == "dispatch_intent":
        return runtime.dispatch_intent(request["url"])
    if operation == "chat_transition":
        return runtime.dispatch_chat_transition(request["account"],
            request.get("context", {}))
    if operation == "plugin_hook":
        return runtime.dispatch_event_hook(
            request["kind"], request["event_name"], request["account"],
            request.get("payload"), error=request.get("error"))
    if operation == "app_event":
        return runtime.app_event(request["event"])
    if operation == "shutdown":
        errors = runtime.close()
        if errors:
            raise RuntimeError("; ".join(f"{name}: {error}" for name, error in errors))
        return None
    raise ValueError(f"Unknown operation: {operation}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", help="Path to persistent plugin state")
    args = parser.parse_args()
    registry = PluginRegistry(args.registry) if args.registry else None
    if registry is not None:
        from file_utils import configure
        configure(registry.path.parent / "data")
    runtime = PluginRuntime(
        registry.path.parent / "libs" if registry is not None else None)
    from android_telegram import _DesktopPluginsController
    _DesktopPluginsController.getInstance()._registry = registry
    if registry is not None:
        from android_telegram import _DesktopPillStackConfig
        _DesktopPillStackConfig.loadPillsLayout(
            registry.path.parent / "pill-stack.json")
    output = sys.stdout
    output_lock = threading.RLock()
    sys.stdout = sys.stderr

    def emit_async_effect(effect):
        event = json.dumps({"event": "effects", "effects": [effect]},
            ensure_ascii=True) + "\n"
        with output_lock:
            output.write(event)
            output.flush()

    from desktop_effects import set_async_effect_sink
    previous_async_sink = set_async_effect_sink(emit_async_effect)
    try:
        for line in sys.stdin:
            request_id = None
            request = None
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise TypeError("Request must be an object")
                request_id = request.get("request_id")
                # Plugins may print; keep protocol output separate from their output.
                from desktop_effects import collect_effects
                with collect_effects() as effects, contextlib.redirect_stdout(sys.stderr):
                    result = dispatch(runtime, request, registry)
                    if registry is not None and request.get("op") in {
                        "send_message", "request_result", "plugin_hook", "invoke_menu_item",
                        "invoke_setting_action", "custom_setting_view_action",
                        "invoke_pill", "app_event", "open_file",
                        "alert_dialog_action", "alert_dialog_closed",
                        "notification_event",
                        "dispatch_back_pressed",
                        "connection_state_changed",
                    }:
                        registry.sync_runtime_settings(runtime)
                response = {"request_id": request_id, "ok": True, "result": result}
                if effects:
                    response["effects"] = effects
                encoded = json.dumps(response, ensure_ascii=True)
            except Exception as error:
                encoded = json.dumps({"request_id": request_id, "ok": False,
                                      "error": f"{type(error).__name__}: {error}"}, ensure_ascii=True)
            with output_lock:
                output.write(encoded + "\n")
                output.flush()
            if isinstance(request, dict) and request.get("op") == "shutdown":
                break
    finally:
        with contextlib.redirect_stdout(sys.stderr):
            try:
                runtime.close()
            finally:
                set_async_effect_sink(previous_async_sink)


if __name__ == "__main__":
    main()
