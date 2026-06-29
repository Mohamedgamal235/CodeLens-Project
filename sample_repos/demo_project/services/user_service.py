from repositories.user_repository import UserRepository


class UserService:
    def __init__(self):
        self.user_repository = UserRepository()

    def get_user_profile(self, user_id: int):
        if user_id <= 0:
            raise ValueError("Invalid user id")

        user = self.user_repository.get_by_id(user_id)

        if user is None:
            return {
                "status": "not_found",
                "data": None,
            }

        return {
            "status": "success",
            "data": user,
        }

    def calculate_user_score(self, uploads_count: int, active_days: int):
        score = uploads_count * 10

        if active_days > 30:
            score += 50
        elif active_days > 10:
            score += 20
        else:
            score += 5

        return score
