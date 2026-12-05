from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.repositories.item_repository import ItemRepository
from app.schemas.item import ItemCreate
from app.models.item import Item

class ItemService:
    def __init__(self, db: Session):
        self.repository = ItemRepository(db)

    def list_items(self, skip: int = 0, limit: int = 100) -> list[Item]:
        return self.repository.get_all(skip=skip, limit=limit)

    def create_new_item(self, item_in: ItemCreate) -> Item:
        #Test logic
        existing_item = self.repository.get_by_name(item_in.name)
        if existing_item:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Sản phẩm '{item_in.name}' đã tồn tại."
            )
        return self.repository.create(item_in)