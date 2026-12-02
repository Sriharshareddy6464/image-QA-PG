import numpy as np


def _rgb(image: "np.ndarray") -> "np.ndarray":
    import cv2

    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def extract(image: "np.ndarray") -> dict:
    try:
        import mediapipe as mp
    except Exception as exc:
        return {
            "status": "unavailable",
            "error": f"mediapipe is not installed ({exc.__class__.__name__})",
        }

    rgb = _rgb(image)
    height, width = rgb.shape[:2]
    faces: list[dict] = []
    poses: list[dict] = []

    try:
        with mp.solutions.face_mesh.FaceMesh(
            static_image_mode=True, max_num_faces=6, refine_landmarks=False
        ) as mesh:
            result = mesh.process(rgb)
            for face in result.multi_face_landmarks or []:
                nose = face.landmark[1]
                left_eye = face.landmark[33]
                right_eye = face.landmark[263]
                eye_center_x = (left_eye.x + right_eye.x) / 2
                yaw = round((nose.x - eye_center_x) / max(0.0001, abs(right_eye.x - left_eye.x)), 3)
                roll = round(
                    np.degrees(np.arctan2(right_eye.y - left_eye.y, right_eye.x - left_eye.x)),
                    1,
                )
                faces.append(
                    {
                        "bbox": {
                            "x": round(min(point.x for point in face.landmark), 4),
                            "y": round(min(point.y for point in face.landmark), 4),
                            "width": round(
                                max(point.x for point in face.landmark)
                                - min(point.x for point in face.landmark),
                                4,
                            ),
                            "height": round(
                                max(point.y for point in face.landmark)
                                - min(point.y for point in face.landmark),
                                4,
                            ),
                        },
                        "yaw_estimate": yaw,
                        "roll_degrees": roll,
                        "facing": "left" if yaw < -0.18 else "right" if yaw > 0.18 else "front",
                    }
                )
    except Exception:
        pass

    try:
        with mp.solutions.pose.Pose(
            static_image_mode=True, model_complexity=1, enable_segmentation=False
        ) as pose:
            result = pose.process(rgb)
            if result.pose_landmarks:
                points = result.pose_landmarks.landmark
                visible = [point for point in points if point.visibility > 0.35]
                left = points[11]
                right = points[12]
                poses.append(
                    {
                        "visible_landmarks": len(visible),
                        "bbox": {
                            "x": round(min(point.x for point in visible), 4) if visible else None,
                            "y": round(min(point.y for point in visible), 4) if visible else None,
                            "width": round(
                                max(point.x for point in visible)
                                - min(point.x for point in visible),
                                4,
                            )
                            if visible
                            else None,
                            "height": round(
                                max(point.y for point in visible)
                                - min(point.y for point in visible),
                                4,
                            )
                            if visible
                            else None,
                        },
                        "shoulder_tilt_degrees": round(
                            np.degrees(np.arctan2(right.y - left.y, right.x - left.x)), 1
                        )
                        if left.visibility > 0.3 and right.visibility > 0.3
                        else None,
                    }
                )
    except Exception:
        pass

    return {
        "status": "ok",
        "engine": "mediapipe",
        "image": {"width": int(width), "height": int(height)},
        "faces": len(faces),
        "poses": len(poses),
        "face_details": faces[:6],
        "pose_details": poses[:3],
        "note": "Landmarks are approximate and may be incomplete under occlusion.",
    }
