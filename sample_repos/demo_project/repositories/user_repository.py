class UserRepository:
    def __init__(self):
        self.users = {
            1: {
                "id": 1,
                "name": "Test User",
                "email": "test@example.com",
            }
        }

    def get_by_id(self, user_id: int):
        return self.users.get(user_id)
