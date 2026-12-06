from sqlalchemy.orm import Session
from app.models.item import Item
from app.schemas.item import ItemCreate

class ItemRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_all(self, skip: int = 0, limit: int = 100) -> list[Item]:
        return self.db.query(Item).offset(skip).limit(limit).all()

    def get_by_name(self, name: str) -> Item | None:
        return self.db.query(Item).filter(Item.name == name).first()

    def create(self, item_data: ItemCreate) -> Item:
        db_item = Item(**item_data.model_dump())
        self.db.add(db_item)
        self.db.commit()
        self.db.refresh(db_item)
        return db_item