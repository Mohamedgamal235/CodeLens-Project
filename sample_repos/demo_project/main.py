from services.user_service import UserService


def main():
    user_service = UserService()
    user = user_service.get_user_profile(user_id=1)
    print(user)


if __name__ == "__main__":
    main()
