class_name ExploredTrail
extends Node3D

const MazeInputActions = preload("res://scripts/input_actions.gd")

@export var player_path: NodePath
@export var width := 1.95
@export var width_scale := 0.65
@export var thickness := 0.15
@export var surface_lift := 2.0
@export var player_gap := 2.8
@export var starts_visible := true

var _static_mesh_instance: MeshInstance3D
var _dynamic_mesh_instance: MeshInstance3D
var _material := StandardMaterial3D.new()
var _last_static_nodes: Array = []
var _last_static_cut_s := 0.0
var _has_static_state := false
var _last_dynamic_nodes: Array = []
var _last_dynamic_tip := Vector3.ZERO
var _last_dynamic_from_s := 0.0
var _last_dynamic_to_s := 0.0
var _has_dynamic_state := false


func _ready() -> void:
	name = "ExploredTrail"
	visible = starts_visible
	_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_material.albedo_color = Color(1.0, 0.02, 0.0)
	_material.emission_enabled = true
	_material.emission = Color(1.0, 0.02, 0.0)
	_material.emission_energy_multiplier = 0.2
	_material.roughness = 0.55
	_static_mesh_instance = _trail_mesh_instance("StaticTrailMesh")
	add_child(_static_mesh_instance)
	_dynamic_mesh_instance = _trail_mesh_instance("DynamicTrailMesh")
	add_child(_dynamic_mesh_instance)


func apply_plan_options(options: Dictionary) -> void:
	if options.has("solution_width"):
		width = float(options["solution_width"]) * width_scale
	if options.has("solution_thickness"):
		thickness = float(options["solution_thickness"])
	if options.has("solution_lift"):
		surface_lift = float(options["solution_lift"])


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed(MazeInputActions.TRAIL_TOGGLE):
		visible = not visible
		if visible:
			_refresh_mesh()
		get_viewport().set_input_as_handled()


func _process(_delta: float) -> void:
	if not visible:
		return
	_refresh_mesh()


func _refresh_mesh() -> void:
	var player := get_node_or_null(player_path) as PlayerController
	if player == null:
		_clear_mesh()
		return
	var state := player.get_explored_trail_state()
	var nodes: Array = state.get("nodes", [])
	var tip: Variant = state.get("tip", null)
	if nodes.size() < 2 or not (tip is Vector3):
		_clear_mesh()
	else:
		_update_meshes(nodes, tip)


func _clear_mesh() -> void:
	_static_mesh_instance.mesh = null
	_dynamic_mesh_instance.mesh = null
	_last_static_nodes.clear()
	_last_dynamic_nodes.clear()
	_has_static_state = false
	_has_dynamic_state = false


func _trail_mesh_instance(instance_name: String) -> MeshInstance3D:
	var mesh_instance := MeshInstance3D.new()
	mesh_instance.name = instance_name
	mesh_instance.material_override = _material
	return mesh_instance


func _update_meshes(nodes: Array, tip: Vector3) -> void:
	var distances := _path_distances(nodes)
	var cut_s := _tip_distance(nodes, distances, tip) - player_gap
	if cut_s <= 0.0:
		_clear_mesh()
		return
	var static_cut_s := _static_cut_distance(nodes, distances, cut_s)
	if not _same_static_state(nodes, static_cut_s):
		_static_mesh_instance.mesh = _build_mesh_range_or_null(nodes, distances, 0.0, static_cut_s)
		_last_static_nodes = nodes.duplicate()
		_last_static_cut_s = static_cut_s
		_has_static_state = true
	if not _same_dynamic_state(nodes, tip, static_cut_s, cut_s):
		_dynamic_mesh_instance.mesh = _build_mesh_range_or_null(nodes, distances, static_cut_s, cut_s)
		_last_dynamic_nodes = nodes.duplicate()
		_last_dynamic_tip = tip
		_last_dynamic_from_s = static_cut_s
		_last_dynamic_to_s = cut_s
		_has_dynamic_state = true


func _same_static_state(nodes: Array, cut_s: float) -> bool:
	return _has_static_state and _last_static_cut_s == cut_s and _same_nodes(_last_static_nodes, nodes)


func _same_dynamic_state(nodes: Array, tip: Vector3, from_s: float, to_s: float) -> bool:
	return (
		_has_dynamic_state
		and _last_dynamic_tip == tip
		and _last_dynamic_from_s == from_s
		and _last_dynamic_to_s == to_s
		and _same_nodes(_last_dynamic_nodes, nodes)
	)


func _same_nodes(left: Array, right: Array) -> bool:
	if left.size() != right.size():
		return false
	for index in range(left.size()):
		if left[index] != right[index]:
			return false
	return true


func _static_cut_distance(nodes: Array, distances: Array[float], cut_s: float) -> float:
	if nodes.size() < 2:
		return 0.0
	var active_node_margin := maxf(player_gap, width / 2.0)
	return minf(maxf(distances[nodes.size() - 2] - active_node_margin, 0.0), cut_s)


func _build_mesh_range_or_null(
	nodes: Array,
	distances: Array[float],
	from_s: float,
	to_s: float
) -> ArrayMesh:
	if to_s <= from_s:
		return null
	return _build_mesh_range(nodes, distances, from_s, to_s)


func _build_mesh_range(nodes: Array, distances: Array[float], from_s: float, to_s: float) -> ArrayMesh:
	var surface := SurfaceTool.new()
	surface.begin(Mesh.PRIMITIVE_TRIANGLES)
	for index in range(nodes.size()):
		_add_node_range(surface, nodes, distances, index, from_s, to_s)
	for index in range(nodes.size() - 1):
		_add_connector_range(surface, nodes, distances, index, from_s, to_s)
	return surface.commit()


func _add_node_range(
	surface: SurfaceTool,
	nodes: Array,
	distances: Array[float],
	index: int,
	from_s: float,
	to_s: float
) -> void:
	var half_width := width / 2.0
	var center_s := distances[index]
	var cap_from_s := maxf(center_s - half_width, 0.0)
	var cap_to_s := center_s + half_width
	var clipped_from_s := maxf(cap_from_s, from_s)
	var clipped_to_s := minf(cap_to_s, to_s)
	if clipped_to_s <= clipped_from_s:
		return
	if clipped_from_s <= cap_from_s + 0.001 and clipped_to_s >= cap_to_s - 0.001:
		_add_cap(surface, nodes[index])
		return
	var direction := _node_range_direction(nodes, distances, index, clipped_from_s, clipped_to_s)
	if direction == Vector3.ZERO:
		return
	_add_cap_slice(surface, nodes[index], direction, clipped_from_s - center_s, clipped_to_s - center_s)


func _add_connector_range(
	surface: SurfaceTool,
	nodes: Array,
	distances: Array[float],
	index: int,
	from_s: float,
	to_s: float
) -> void:
	var half_width := width / 2.0
	var start_s := distances[index] + half_width
	var end_s := distances[index + 1] - half_width
	var clipped_start_s := maxf(start_s, from_s)
	var clipped_end_s := minf(end_s, to_s)
	if clipped_end_s <= clipped_start_s:
		return
	_add_segment_between_points(
		surface,
		_point_on_connector(nodes[index], nodes[index + 1], distances[index], distances[index + 1], clipped_start_s),
		_point_on_connector(nodes[index], nodes[index + 1], distances[index], distances[index + 1], clipped_end_s),
	)


func _add_segment_between_points(surface: SurfaceTool, start: Vector3, end: Vector3) -> void:
	var flat_delta := Vector3(end.x - start.x, 0.0, end.z - start.z)
	if flat_delta.length_squared() == 0.0:
		return
	var normal := Vector3(-flat_delta.z, 0.0, flat_delta.x).normalized() * (width / 2.0)
	_add_rect_prism(
		surface,
		start + normal,
		end + normal,
		end - normal,
		start - normal,
	)


func _add_cap(surface: SurfaceTool, point: Vector3) -> void:
	var half_width := width / 2.0
	var top := point.y + surface_lift
	var a_top := Vector3(point.x - half_width, top, point.z - half_width)
	var b_top := Vector3(point.x + half_width, top, point.z - half_width)
	var c_top := Vector3(point.x + half_width, top, point.z + half_width)
	var d_top := Vector3(point.x - half_width, top, point.z + half_width)
	var a_bottom := a_top - Vector3.UP * thickness
	var b_bottom := b_top - Vector3.UP * thickness
	var c_bottom := c_top - Vector3.UP * thickness
	var d_bottom := d_top - Vector3.UP * thickness
	_add_prism(surface, a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _add_cap_slice(
	surface: SurfaceTool,
	center: Vector3,
	direction: Vector3,
	from: float,
	to: float
) -> void:
	var half_width := width / 2.0
	var clamped_from := clampf(from, -half_width, half_width)
	var clamped_to := clampf(to, -half_width, half_width)
	if clamped_to <= clamped_from:
		return
	var right := Vector3(-direction.z, 0.0, direction.x)
	var start_center := center + direction * clamped_from
	var end_center := center + direction * clamped_to
	_add_rect_prism(
		surface,
		start_center + right * half_width,
		end_center + right * half_width,
		end_center - right * half_width,
		start_center - right * half_width,
	)


func _add_rect_prism(
	surface: SurfaceTool,
	a_center: Vector3,
	b_center: Vector3,
	c_center: Vector3,
	d_center: Vector3
) -> void:
	var a_top := a_center + Vector3.UP * surface_lift
	var b_top := b_center + Vector3.UP * surface_lift
	var c_top := c_center + Vector3.UP * surface_lift
	var d_top := d_center + Vector3.UP * surface_lift
	var a_bottom := a_top - Vector3.UP * thickness
	var b_bottom := b_top - Vector3.UP * thickness
	var c_bottom := c_top - Vector3.UP * thickness
	var d_bottom := d_top - Vector3.UP * thickness
	_add_prism(surface, a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _add_prism(
	surface: SurfaceTool,
	a_top: Vector3,
	b_top: Vector3,
	c_top: Vector3,
	d_top: Vector3,
	a_bottom: Vector3,
	b_bottom: Vector3,
	c_bottom: Vector3,
	d_bottom: Vector3
) -> void:
	_add_triangle(surface, a_top, b_top, c_top)
	_add_triangle(surface, a_top, c_top, d_top)
	_add_triangle(surface, a_bottom, c_bottom, b_bottom)
	_add_triangle(surface, a_bottom, d_bottom, c_bottom)
	_add_triangle(surface, a_top, a_bottom, b_bottom)
	_add_triangle(surface, a_top, b_bottom, b_top)
	_add_triangle(surface, b_top, b_bottom, c_bottom)
	_add_triangle(surface, b_top, c_bottom, c_top)
	_add_triangle(surface, c_top, c_bottom, d_bottom)
	_add_triangle(surface, c_top, d_bottom, d_top)
	_add_triangle(surface, d_top, d_bottom, a_bottom)
	_add_triangle(surface, d_top, a_bottom, a_top)


func _add_triangle(surface: SurfaceTool, a: Vector3, b: Vector3, c: Vector3) -> void:
	var normal := (b - a).cross(c - a).normalized()
	for point in [a, b, c]:
		surface.set_normal(normal)
		surface.add_vertex(point)


func _flat_direction(start: Vector3, end: Vector3) -> Vector3:
	var delta := Vector3(end.x - start.x, 0.0, end.z - start.z)
	if delta.length_squared() == 0.0:
		return Vector3.ZERO
	return delta.normalized()


func _flat_distance(start: Vector3, end: Vector3) -> float:
	return Vector2(end.x - start.x, end.z - start.z).length()


func _path_distances(nodes: Array) -> Array[float]:
	var distances: Array[float] = [0.0]
	for index in range(nodes.size() - 1):
		distances.append(distances[-1] + _flat_distance(nodes[index], nodes[index + 1]))
	return distances


func _tip_distance(nodes: Array, distances: Array[float], tip: Vector3) -> float:
	var index := nodes.size() - 2
	var start: Vector3 = nodes[index]
	var end: Vector3 = nodes[index + 1]
	var direction := _flat_direction(start, end)
	if direction == Vector3.ZERO:
		return distances[index]
	var progress := clampf(_signed_flat_distance(start, tip, direction), 0.0, distances[index + 1] - distances[index])
	return distances[index] + progress


func _signed_flat_distance(start: Vector3, end: Vector3, direction: Vector3) -> float:
	var delta := Vector3(end.x - start.x, 0.0, end.z - start.z)
	return delta.dot(direction)


func _point_on_connector(
	start: Vector3,
	end: Vector3,
	start_s: float,
	end_s: float,
	position_s: float
) -> Vector3:
	var half_width := width / 2.0
	var connector_start_s := start_s + half_width
	var connector_end_s := end_s - half_width
	var flat_t := clampf(
		(position_s - start_s) / maxf(end_s - start_s, 0.001),
		0.0,
		1.0,
	)
	var height_t := clampf(
		(position_s - connector_start_s) / maxf(connector_end_s - connector_start_s, 0.001),
		0.0,
		1.0,
	)
	return Vector3(
		lerpf(start.x, end.x, flat_t),
		lerpf(start.y, end.y, height_t),
		lerpf(start.z, end.z, flat_t),
	)


func _node_clip_direction(
	nodes: Array,
	distances: Array[float],
	index: int,
	cut_s: float
) -> Vector3:
	if index < nodes.size() - 1 and cut_s >= distances[index]:
		return _flat_direction(nodes[index], nodes[index + 1])
	if index > 0:
		return _flat_direction(nodes[index - 1], nodes[index])
	if index < nodes.size() - 1:
		return _flat_direction(nodes[index], nodes[index + 1])
	return Vector3.ZERO


func _node_range_direction(
	nodes: Array,
	distances: Array[float],
	index: int,
	from_s: float,
	to_s: float
) -> Vector3:
	var center_s := distances[index]
	if from_s >= center_s and index < nodes.size() - 1:
		return _flat_direction(nodes[index], nodes[index + 1])
	if to_s <= center_s and index > 0:
		return _flat_direction(nodes[index - 1], nodes[index])
	return _node_clip_direction(nodes, distances, index, to_s)
