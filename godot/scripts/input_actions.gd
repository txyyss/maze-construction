class_name MazeInputActions
extends RefCounted

const MOVE_FORWARD := "move_forward"
const MOVE_BACKWARD := "move_backward"
const MOVE_LEFT := "move_left"
const MOVE_RIGHT := "move_right"
const CAMERA_TOGGLE_OVERVIEW := "camera_toggle_overview"
const CAMERA_ORBIT_LEFT := "camera_orbit_left"
const CAMERA_ORBIT_RIGHT := "camera_orbit_right"
const CAMERA_ORBIT_MOUSE := "camera_orbit_mouse"
const CAMERA_PITCH_UP := "camera_pitch_up"
const CAMERA_PITCH_DOWN := "camera_pitch_down"
const CAMERA_ZOOM_IN := "camera_zoom_in"
const CAMERA_ZOOM_OUT := "camera_zoom_out"
const TRAIL_TOGGLE := "trail_toggle"
const AUTO_SOLVE_TOGGLE := "auto_solve_toggle"
const AUTO_SPEED_DOWN := "auto_speed_down"
const AUTO_SPEED_UP := "auto_speed_up"
const RESET_TO_START := "reset_to_start"


static func ensure_defaults() -> void:
	_ensure_action(MOVE_FORWARD, [_key(KEY_W), _key(KEY_UP)])
	_ensure_action(MOVE_BACKWARD, [_key(KEY_S), _key(KEY_DOWN)])
	_ensure_action(MOVE_LEFT, [_key(KEY_A), _key(KEY_LEFT)])
	_ensure_action(MOVE_RIGHT, [_key(KEY_D), _key(KEY_RIGHT)])
	_ensure_action(CAMERA_TOGGLE_OVERVIEW, [_key(KEY_TAB)])
	_ensure_action(CAMERA_ORBIT_LEFT, [_key(KEY_Q)])
	_ensure_action(CAMERA_ORBIT_RIGHT, [_key(KEY_E)])
	_ensure_action(CAMERA_ORBIT_MOUSE, [_mouse_button(MOUSE_BUTTON_RIGHT)])
	_ensure_action(CAMERA_PITCH_UP, [_key(KEY_R)])
	_ensure_action(CAMERA_PITCH_DOWN, [_key(KEY_F)])
	_ensure_action(CAMERA_ZOOM_IN, [_key(KEY_EQUAL), _key(KEY_PLUS), _mouse_button(MOUSE_BUTTON_WHEEL_UP)])
	_ensure_action(CAMERA_ZOOM_OUT, [_key(KEY_MINUS), _mouse_button(MOUSE_BUTTON_WHEEL_DOWN)])
	_ensure_action(TRAIL_TOGGLE, [_key(KEY_T)])
	_ensure_action(AUTO_SOLVE_TOGGLE, [_key(KEY_SPACE)])
	_ensure_action(AUTO_SPEED_DOWN, [_key(KEY_BRACKETLEFT)])
	_ensure_action(AUTO_SPEED_UP, [_key(KEY_BRACKETRIGHT)])
	_ensure_action(RESET_TO_START, [_key(KEY_BACKSPACE)])


static func _ensure_action(action: StringName, events: Array[InputEvent]) -> void:
	if not InputMap.has_action(action):
		InputMap.add_action(action)
	if not InputMap.action_get_events(action).is_empty():
		return
	for event in events:
		InputMap.action_add_event(action, event)


static func _key(keycode: Key) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	return event


static func _mouse_button(button_index: MouseButton) -> InputEventMouseButton:
	var event := InputEventMouseButton.new()
	event.button_index = button_index
	return event
