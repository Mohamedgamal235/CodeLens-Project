from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.db.database import Base


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(String, ForeignKey("projects.id"), nullable=False, index=True)

    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    provider = Column(String, nullable=False, default="retrieval_only")
    model_name = Column(String, nullable=True)
    sources_json = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
