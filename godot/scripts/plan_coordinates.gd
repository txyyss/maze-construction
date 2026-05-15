class_name PlanCoordinates
extends RefCounted

const SCALE := 1.0


static func point2(value: Variant) -> Vector2:
	return Vector2(float(value[0]), float(value[1]))


static func point3(value: Variant) -> Vector3:
	if value is Vector3:
		return Vector3(value.x, value.z, -value.y) * SCALE
	return Vector3(float(value[0]), float(value[2]), -float(value[1])) * SCALE
