from typing import List

from sqlalchemy.orm import Session

from app.models.chat import ChatMessage


class ChatRepository:
    def create_message(self, db: Session, message: ChatMessage) -> ChatMessage:
        db.add(message)
        db.commit()
        db.refresh(message)
        return message

    def get_project_history(self, db: Session, project_id: str, limit: int = 50) -> List[ChatMessage]:
        return (
            db.query(ChatMessage)
            .filter(ChatMessage.project_id == project_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
            .all()
        )
