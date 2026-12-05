import json, os
import threading
from filelock import FileLock

DATA_DIR = "data"
CONFIG_FILE = os.path.join(DATA_DIR, 'config_data.json')
LLM_API_COMPLETIONS = 'completions'
LLM_API_DECISIONS = 'decisions'
LLM_API_TYPES = (LLM_API_COMPLETIONS, LLM_API_DECISIONS)

_config_locks = {}
_config_locks_guard = threading.Lock()


def get_config_lock(config_file):
    """Share a reentrant file lock for config updates and task-start decisions."""
    with _config_locks_guard:
        if config_file not in _config_locks:
            _config_locks[config_file] = FileLock(config_file + ".lock", timeout=10)
        return _config_locks[config_file]


def _get_default_time_slot():
    return {"id": 1, "name": "默认时段", "start_hour": 8, "start_minute": 0, "start_second": 0, "end_hour": 22, "end_minute": 0, "end_second": 0}

def _get_default_config():
    cfg = {
        "api_id": None,
        "api_hash": None,
        "users": [],
        "bots": [],
        "chats": [],
        "checkin_tasks": [],
        "scheduler_enabled": False,
        "scheduler_time_slots": [_get_default_time_slot()],
        "web_users": [],
        "notification_settings": {
            "enabled": False,
            "bot_token": "",
            "chat_id": "",
            "api_base_url": "https://api.telegram.org"
        },
        "llm_settings": {
            "api_type": LLM_API_COMPLETIONS,
            "api_url": "",
            "api_key": "",
            "model_name": ""
        }
    }
    default_slot_id = 1
    if cfg["scheduler_time_slots"] and isinstance(cfg["scheduler_time_slots"][0], dict):
        default_slot_id = cfg["scheduler_time_slots"][0].get("id", 1)
    
    for task in cfg["checkin_tasks"]:
        task.setdefault("selected_time_slot_id", default_slot_id)
    return cfg

def load_config():
    if not os.path.exists(CONFIG_FILE):
        default_config = _get_default_config()
        save_config(default_config)
        return default_config
    
    with get_config_lock(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)

    config.setdefault("api_id", None)
    config.setdefault("api_hash", None)
    config.setdefault("users", [])
    config.setdefault("bots", [])
    config.setdefault("chats", [])
    config.setdefault("checkin_tasks", [])
    config.setdefault("scheduler_enabled", False)
    config.setdefault("web_users", [])
    notification_settings = config.setdefault("notification_settings", {})
    if not isinstance(notification_settings, dict):
        notification_settings = {}
        config["notification_settings"] = notification_settings
    notification_settings.setdefault("enabled", False)
    notification_settings.setdefault("bot_token", "")
    notification_settings.setdefault("chat_id", "")
    notification_settings.setdefault("api_base_url", "https://api.telegram.org")

    llm_settings = config.setdefault("llm_settings", {})
    if not isinstance(llm_settings, dict):
        raise ValueError("配置项 llm_settings 必须是 JSON 对象。")
    llm_settings.setdefault("api_type", LLM_API_COMPLETIONS)
    llm_settings.setdefault("api_url", "")
    llm_settings.setdefault("api_key", "")
    llm_settings.setdefault("model_name", "")

    migrated_to_slots_this_run = False

    if not config.get("scheduler_time_slots") or not isinstance(config.get("scheduler_time_slots"), list):
        if "scheduler_range_start_hour" in config:
            start_h = config.pop("scheduler_range_start_hour")
            start_m = config.pop("scheduler_range_start_minute", 0)
            end_h = config.pop("scheduler_range_end_hour", 22)
            end_m = config.pop("scheduler_range_end_minute", 0)
            config["scheduler_time_slots"] = [{
                "id": 1, "name": "迁移时段 (范围)",
                "start_hour": start_h, "start_minute": start_m,
                "end_hour": end_h, "end_minute": end_m
            }]
            migrated_to_slots_this_run = True
        elif "scheduler_time_hour" in config:
            start_h = config.pop("scheduler_time_hour")
            start_m = config.pop("scheduler_time_minute", 0)
            config["scheduler_time_slots"] = [{
                "id": 1, "name": "迁移时段 (旧)",
                "start_hour": start_h, "start_minute": start_m, "start_second": 0,
                "end_hour": 22, "end_minute": 0, "end_second": 0
            }]
            migrated_to_slots_this_run = True
        else:
            config["scheduler_time_slots"] = [_get_default_time_slot()]
        
        if config.get("checkin_tasks"):
             migrated_to_slots_this_run = True


    if not config.get("scheduler_time_slots") or not isinstance(config.get("scheduler_time_slots"), list) or not config["scheduler_time_slots"]:
        config["scheduler_time_slots"] = [_get_default_time_slot()]
        if config.get("checkin_tasks"):
            migrated_to_slots_this_run = True

    default_slot_id_for_tasks = 1
    if config["scheduler_time_slots"] and isinstance(config["scheduler_time_slots"][0], dict):
        for slot in config["scheduler_time_slots"]:
            slot.setdefault("start_second", 0)
            slot.setdefault("end_second", 0)
        first_slot_id = config["scheduler_time_slots"][0].get("id")
        if isinstance(first_slot_id, int):
             default_slot_id_for_tasks = first_slot_id
        
    for task in config.get("checkin_tasks", []):
        task.setdefault("enabled", True)
        if "selected_time_slot_id" not in task or migrated_to_slots_this_run:
            task["selected_time_slot_id"] = default_slot_id_for_tasks
            
    return config

def save_config(config_data):
    os.makedirs(DATA_DIR, exist_ok=True)
    with get_config_lock(CONFIG_FILE):
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, indent=2, ensure_ascii=False)

def migrate_session_names():
    config = load_config()
    migrated = False
    for user in config.get('users', []):
        session_name = user.get('session_name')
        if session_name and ('/' in session_name or '\\' in session_name):
            base_name = os.path.basename(session_name)
            clean_name = os.path.splitext(base_name)[0]
            user['session_name'] = clean_name
            migrated = True
    
    if migrated:
        save_config(config)
        print("Configuration updated: Session names have been migrated to the new format.")
