class_name CameraController
extends Node3D

const MazeInputActions = preload("res://scripts/input_actions.gd")
const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

@export var target_path: NodePath
@export var distance := 42.0
@export var look_height := 2.0
@export var follow_lerp := 10.0
@export var orbit_yaw_degrees := 0.0
@export_range(0.0, 90.0, 1.0) var pitch_degrees := 28.0
@export var orbit_rotate_speed_degrees := 90.0
@export var pitch_rotate_speed_degrees := 45.0
@export var mouse_orbit_sensitivity := 0.005
@export var min_distance := 8.0
@export var max_distance := 1000.0
@export var mouse_zoom_factor := 0.88
@export var keyboard_zoom_speed := 48.0
@export var overview_depth_ratio := 0.55
@export var overview_fit_margin := 1.06
@export var mode_transition_seconds := 0.65

var camera: Camera3D
var overview := false
var overview_center := Vector3.ZERO
var overview_distance := 80.0
var _orbit_yaw := 0.0
var _pitch := 0.0
var _overview_pitch := 0.0
var _overview_distance_initialized := false
var _overview_min_point := Vector3.ZERO
var _overview_max_point := Vector3.ZERO
var _has_overview_bounds := false
var _last_viewport_size := Vector2.ZERO
var _follow_base := Vector3.ZERO
var _has_follow_base := false
var _transition_active := false
var _transition_elapsed := 0.0
var _transition_start_position := Vector3.ZERO
var _transition_start_basis := Basis.IDENTITY
var _tab_was_pressed := false


func _ready() -> void:
	_orbit_yaw = deg_to_rad(orbit_yaw_degrees)
	_pitch = deg_to_rad(pitch_degrees)
	_overview_pitch = _initial_overview_pitch()
	camera = Camera3D.new()
	camera.name = "FollowCamera"
	camera.fov = 62.0
	camera.near = 0.05
	camera.far = 5000.0
	add_child(camera)
	_update_overview_fit()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_MOUSE):
		if overview:
			return
		_orbit_yaw -= event.relative.x * mouse_orbit_sensitivity
		_pitch = clampf(_pitch - event.relative.y * mouse_orbit_sensitivity, 0.0, PI / 2.0)
	elif event is InputEventMagnifyGesture:
		_set_active_distance(_active_distance() / maxf(event.factor, 0.01))
	elif event is InputEventMouseButton:
		if event.is_action_pressed(MazeInputActions.CAMERA_ZOOM_IN):
			_set_active_distance(_active_distance() * mouse_zoom_factor)
		elif event.is_action_pressed(MazeInputActions.CAMERA_ZOOM_OUT):
			_set_active_distance(_active_distance() / mouse_zoom_factor)


func _process(delta: float) -> void:
	var tab_pressed := Input.is_action_pressed(MazeInputActions.CAMERA_TOGGLE_OVERVIEW)
	if tab_pressed and not _tab_was_pressed:
		overview = not overview
		_start_mode_transition()
	_tab_was_pressed = tab_pressed

	var target := get_node_or_null(target_path) as Node3D
	if target != null:
		_update_follow_base(target.global_position, delta)
	var desired := _desired_camera_transform(target, delta)
	if _transition_active:
		_apply_mode_transition(desired, delta)
		return
	camera.global_position = desired.origin
	camera.global_basis = desired.basis


func _desired_camera_transform(target: Node3D, delta: float) -> Transform3D:
	if overview:
		_update_overview_pitch(delta)
		_update_overview_zoom(delta)
		_update_overview_fit_if_needed()
		return _looking_at_transform(
			overview_center + _overview_offset_direction() * overview_distance,
			overview_center,
			_overview_up_hint(),
		)
	if target == null:
		return camera.global_transform
	_update_orbit(delta)
	_update_zoom(delta)
	return _looking_at_transform(
		_follow_base + _camera_offset() * distance,
		_follow_base + Vector3.UP * look_height,
		_camera_up_hint(),
	)


func set_walk_graph(walk_graph: Dictionary) -> void:
	var min_point := Vector3(INF, INF, INF)
	var max_point := Vector3(-INF, -INF, -INF)
	for node in walk_graph.get("nodes", []):
		var point := PlanCoordinates.point3(node["position"])
		min_point = min_point.min(point)
		max_point = max_point.max(point)
	if min_point.x == INF:
		return
	_overview_min_point = min_point
	_overview_max_point = max_point
	_has_overview_bounds = true
	overview_center = (min_point + max_point) / 2.0
	var span: float = maxf(max_point.x - min_point.x, max_point.z - min_point.z)
	distance = maxf(span * 0.16, 34.0)
	_overview_distance_initialized = false
	_update_overview_fit()


func camera_forward_flat() -> Vector3:
	if overview:
		return -_overview_offset_flat()
	return -_camera_offset_flat()


func camera_right_flat() -> Vector3:
	return camera_forward_flat().cross(Vector3.UP).normalized()


func _update_orbit(delta: float) -> void:
	var yaw_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_LEFT):
		yaw_input -= 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_RIGHT):
		yaw_input += 1.0
	if yaw_input != 0.0:
		_orbit_yaw += deg_to_rad(orbit_rotate_speed_degrees) * yaw_input * delta
	_pitch = _pitch_from_input(_pitch, delta)


func _update_overview_pitch(delta: float) -> void:
	_overview_pitch = _pitch_from_input(_overview_pitch, delta)


func _pitch_from_input(current_pitch: float, delta: float) -> float:
	var pitch_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_PITCH_UP):
		pitch_input += 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_PITCH_DOWN):
		pitch_input -= 1.0
	if pitch_input == 0.0:
		return current_pitch
	return clampf(
		current_pitch + deg_to_rad(pitch_rotate_speed_degrees) * pitch_input * delta,
		0.0,
		PI / 2.0,
	)


func _update_zoom(delta: float) -> void:
	_set_distance(_keyboard_zoom_distance(distance, delta))


func _update_overview_zoom(delta: float) -> void:
	_set_overview_distance(_keyboard_zoom_distance(overview_distance, delta))


func _keyboard_zoom_distance(current_distance: float, delta: float) -> float:
	var zoom_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ZOOM_IN):
		zoom_input -= 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ZOOM_OUT):
		zoom_input += 1.0
	if zoom_input == 0.0:
		return current_distance
	return current_distance + zoom_input * keyboard_zoom_speed * delta


func _set_distance(value: float) -> void:
	distance = clampf(value, min_distance, max_distance)


func _set_overview_distance(value: float) -> void:
	overview_distance = clampf(value, min_distance, max_distance)
	_overview_distance_initialized = true


func _set_active_distance(value: float) -> void:
	if overview:
		_set_overview_distance(value)
	else:
		_set_distance(value)


func _active_distance() -> float:
	if overview:
		return overview_distance
	return distance


func _update_follow_base(target_position: Vector3, delta: float) -> void:
	if not _has_follow_base:
		_follow_base = target_position
		_has_follow_base = true
		return
	_follow_base = _follow_base.lerp(target_position, min(1.0, follow_lerp * delta))


func _start_mode_transition() -> void:
	_transition_active = true
	_transition_elapsed = 0.0
	_transition_start_position = camera.global_position
	_transition_start_basis = camera.global_basis


func _apply_mode_transition(target_transform: Transform3D, delta: float) -> void:
	_transition_elapsed += delta
	var duration := maxf(mode_transition_seconds, 0.001)
	var t := smoothstep(0.0, 1.0, min(1.0, _transition_elapsed / duration))
	camera.global_position = _transition_start_position.lerp(target_transform.origin, t)
	camera.global_basis = _transition_start_basis.slerp(target_transform.basis, t)
	if t >= 1.0:
		_transition_active = false


func _looking_at_transform(position: Vector3, target: Vector3, up_hint: Vector3 = Vector3.UP) -> Transform3D:
	var transform := Transform3D(Basis.IDENTITY, position)
	return transform.looking_at(target, up_hint)


func _camera_up_hint() -> Vector3:
	if absf(cos(_pitch)) > 0.001:
		return Vector3.UP
	return -_camera_offset_flat()


func _overview_up_hint() -> Vector3:
	if absf(cos(_overview_pitch)) > 0.001:
		return Vector3.UP
	return -_overview_offset_flat()


func _update_overview_fit_if_needed() -> void:
	var viewport_size := _viewport_size()
	if viewport_size != _last_viewport_size:
		_update_overview_fit()


func _update_overview_fit() -> void:
	if not _has_overview_bounds or camera == null:
		return
	_last_viewport_size = _viewport_size()
	var aspect := _last_viewport_size.x / maxf(_last_viewport_size.y, 1.0)
	var tan_y := tan(deg_to_rad(camera.fov) / 2.0)
	var tan_x := tan_y * aspect
	var forward := -_overview_offset_direction()
	var right := forward.cross(_overview_up_hint()).normalized()
	var up := right.cross(forward).normalized()
	var required_distance := 1.0
	for corner in _overview_corners():
		var offset := corner - overview_center
		var depth_offset := offset.dot(forward)
		required_distance = maxf(
			required_distance,
			absf(offset.dot(right)) * overview_fit_margin / tan_x - depth_offset,
		)
		required_distance = maxf(
			required_distance,
			absf(offset.dot(up)) * overview_fit_margin / tan_y - depth_offset,
		)
		required_distance = maxf(required_distance, -depth_offset + camera.near + 1.0)
	var fit_distance := maxf(required_distance, min_distance)
	if not _overview_distance_initialized:
		overview_distance = fit_distance
		_overview_distance_initialized = true


func _overview_corners() -> Array[Vector3]:
	return [
		Vector3(_overview_min_point.x, _overview_min_point.y, _overview_min_point.z),
		Vector3(_overview_min_point.x, _overview_min_point.y, _overview_max_point.z),
		Vector3(_overview_min_point.x, _overview_max_point.y, _overview_min_point.z),
		Vector3(_overview_min_point.x, _overview_max_point.y, _overview_max_point.z),
		Vector3(_overview_max_point.x, _overview_min_point.y, _overview_min_point.z),
		Vector3(_overview_max_point.x, _overview_min_point.y, _overview_max_point.z),
		Vector3(_overview_max_point.x, _overview_max_point.y, _overview_min_point.z),
		Vector3(_overview_max_point.x, _overview_max_point.y, _overview_max_point.z),
	]


func _viewport_size() -> Vector2:
	return Vector2(get_viewport().get_visible_rect().size)


func _initial_overview_pitch() -> float:
	return clampf(atan2(1.0, maxf(overview_depth_ratio, 0.001)), 0.0, PI / 2.0)


func _overview_offset_direction() -> Vector3:
	var horizontal := cos(_overview_pitch)
	return Vector3(0.0, sin(_overview_pitch), horizontal).normalized()


func _overview_offset_flat() -> Vector3:
	return Vector3(_overview_offset_direction().x, 0.0, _overview_offset_direction().z).normalized()


func _camera_offset() -> Vector3:
	var horizontal := cos(_pitch)
	return Vector3(
		sin(_orbit_yaw) * horizontal,
		sin(_pitch),
		cos(_orbit_yaw) * horizontal,
	).normalized()


func _camera_offset_flat() -> Vector3:
	return Vector3(sin(_orbit_yaw), 0.0, cos(_orbit_yaw)).normalized()
