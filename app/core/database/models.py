from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, Date,
                        DateTime, ForeignKey, Integer, LargeBinary, String,
                        Table, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func, true

from app.core.config.app_config import load_config
from app.core.encryption import CryptData


class Base(DeclarativeBase):
    pass


rooms_users = Table('rooms_users', Base.metadata,
                    Column('room_id', Integer, ForeignKey('rooms.id', ondelete='CASCADE'), primary_key=True),
                    Column('user_id', BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True))


class User(Base):
    __tablename__ = 'users'

    user_id = Column(BigInteger, primary_key=True)
    username = Column(String(256), unique=True, nullable=True)
    first_name = Column(String(128), nullable=True)
    last_name = Column(String(128), nullable=True)
    email = Column(String(64), nullable=True)
    encrypted_address = Column(LargeBinary, nullable=True)
    encrypted_number = Column(LargeBinary, nullable=True)
    # when the address or the phone was entered, for their automatic deletion
    contacts_updated_at = Column(DateTime(timezone=True), nullable=True)
    registered_at = Column(DateTime(timezone=True), server_default=func.now())
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    # set when an administrator blocked the user: the bot does not work for them
    banned_at = Column(DateTime(timezone=True), nullable=True)
    timezone = Column(String(32), nullable=True)
    language = Column(String(3), nullable=True)
    room_owner = relationship("Room", back_populates="owner")
    members = relationship("Room", secondary=rooms_users, back_populates="members")
    # Rows referencing a user are handled by the ON DELETE rules of the
    # database (passive_deletes): the ORM must not try to blank out the
    # primary key of wishes_rooms when a user is deleted.
    wishes_in_room = relationship("WishRoom", back_populates="user",
                                  overlaps="user_wishes", passive_deletes=True)
    user_wishes = relationship("WishRoom", back_populates="user",
                               overlaps="wishes_in_room", passive_deletes=True)
    recipients = relationship("GameResult", foreign_keys='GameResult.recipient_id',
                              back_populates="recipient", passive_deletes=True)
    senders = relationship("GameResult", foreign_keys='GameResult.sender_id',
                           back_populates="sender", passive_deletes=True)

    def get_address(self) -> str | None:
        if self.encrypted_address:
            crypt = CryptData(key=load_config().encryption.key)
            return crypt.decrypt_text(self.encrypted_address)
        return None

    def get_number(self) -> str | None:
        if self.encrypted_number:
            crypt = CryptData(key=load_config().encryption.key)
            return crypt.decrypt_text(self.encrypted_number)
        return None

    def __str__(self):
        return f"User {self.user_id} : {self.username}"


DELIVERY_MAIL = 'mail'
DELIVERY_IN_PERSON = 'in_person'
DELIVERY_MODES = (DELIVERY_MAIL, DELIVERY_IN_PERSON)


class Room(Base):
    __tablename__ = 'rooms'

    id = Column(Integer, primary_key=True)
    name = Column(String(16), nullable=False)
    number = Column(Integer, unique=True, nullable=False)
    budget = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    is_closed = Column(Boolean, default=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    # when the draw is due; emptied once its results are sent, or when it is cancelled
    draw_at = Column(DateTime(timezone=True), nullable=True)
    owner_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True)
    delivery_mode = Column(String(16), nullable=False, default=DELIVERY_MAIL, server_default=DELIVERY_MAIL)
    # the day the gifts are given, a calendar day without a timezone
    exchange_date = Column(Date, nullable=True)
    # set when the owner revealed the Santas to their recipients
    revealed_at = Column(DateTime(timezone=True), nullable=True)
    # False: the owner organizes the room and takes no part in the draw
    owner_plays = Column(Boolean, nullable=False, default=True, server_default=true())
    # "Play again": the game before this one, its pairs are not drawn again
    previous_id = Column(Integer, ForeignKey('rooms.id', ondelete='SET NULL'), nullable=True)
    # who enters by the number has to know the PIN; who has the link with join_key does not
    encrypted_pin = Column(LargeBinary, nullable=True)
    join_key = Column(String(16), nullable=True)

    owner = relationship("User", back_populates="room_owner")
    members = relationship("User", secondary=rooms_users, back_populates="members", lazy="selectin")
    wishes = relationship("WishRoom", back_populates="room",
                          cascade="all, delete-orphan", passive_deletes=True)
    # draw results of a deleted room are removed by ON DELETE CASCADE
    results_of_rooms = relationship("GameResult", back_populates="room", passive_deletes=True)

    def is_player(self, user_id: int) -> bool:
        """A member who takes part in the draw: everyone but an owner who only organizes."""
        return self.owner_plays is not False or user_id != self.owner_id

    @property
    def players(self) -> list["User"]:
        return [member for member in self.members if self.is_player(member.user_id)]

    @property
    def has_pin(self) -> bool:
        return self.encrypted_pin is not None

    @property
    def gifts_are_sent(self) -> bool:
        """Gifts go by post (address and phone needed), not handed over in person."""
        return self.delivery_mode != DELIVERY_IN_PERSON

    def __str__(self):
        return f"Room {self.number}: {self.name}"


class WishRoom(Base):
    __tablename__ = 'wishes_rooms'

    room_id = Column(Integer, ForeignKey('rooms.id', ondelete='CASCADE'), primary_key=True)
    user_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'), primary_key=True)
    wish = Column(String(256), nullable=False)

    room = relationship("Room", back_populates="wishes")
    user = relationship("User", back_populates="user_wishes")


class RoomExclusion(Base):
    """Two members of a room who must not draw each other (first_id < second_id)."""
    __tablename__ = 'room_exclusions'
    __table_args__ = (
        UniqueConstraint('room_id', 'first_id', 'second_id', name='uq_room_exclusions_pair'),
        CheckConstraint('first_id < second_id', name='ck_room_exclusions_ordered'),
    )

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey('rooms.id', ondelete='CASCADE'), nullable=False, index=True)
    first_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)
    second_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'), nullable=False)


class GroupCard(Base):
    """An invitation to a room the bot posted in a group and keeps up to date."""
    __tablename__ = 'group_cards'
    __table_args__ = (UniqueConstraint('room_id', 'chat_id', name='uq_group_cards_room_chat'),)

    id = Column(Integer, primary_key=True)
    # empty: the room was deleted, the card has to say so
    room_id = Column(Integer, ForeignKey('rooms.id', ondelete='SET NULL'), nullable=True)
    chat_id = Column(BigInteger, nullable=False)
    message_id = Column(BigInteger, nullable=False)
    language = Column(String(3), nullable=True)
    # a hash of what the card shows: it is edited only when that changes
    shown = Column(String(64), nullable=False)


class GameResult(Base):
    __tablename__ = 'game_results'

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey('rooms.id', ondelete='CASCADE'))
    recipient_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='SET NULL'))
    sender_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='SET NULL'))
    assigned_at = Column(DateTime(timezone=True), server_default=func.now())
    # marked by the Santa (gift sent or handed over) and by the recipient
    sent_at = Column(DateTime(timezone=True), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=True)
    # the tracking number of the parcel, given by the Santa
    tracking = Column(String(64), nullable=True)
    # the recipient said "Thank you, Santa!"
    thanked_at = Column(DateTime(timezone=True), nullable=True)
    # the Santa got the message with the recipient; empty: it is waiting to be sent again
    result_delivered_at = Column(DateTime(timezone=True), nullable=True)

    room = relationship("Room", back_populates="results_of_rooms")
    recipient = relationship("User", foreign_keys=[recipient_id], back_populates="recipients")
    sender = relationship("User", foreign_keys=[sender_id], back_populates="senders")

    def __str__(self):
        return f"Room {self.room_id}: {self.recipient_id} {self.sender_id}"


class UsersMessages(Base):
    __tablename__ = 'users_messages'

    id = Column(Integer, primary_key=True)
    recipient_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'))
    sender_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='CASCADE'))
    room_id = Column(Integer, ForeignKey('rooms.id', ondelete='CASCADE'))
    message = Column(String(), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)


class Donation(Base):
    """A donation in Telegram Stars (XTR) to support the bot."""
    __tablename__ = 'donations'

    id = Column(Integer, primary_key=True)
    # kept when the user deletes the account: the payment itself happened
    user_id = Column(BigInteger, ForeignKey('users.user_id', ondelete='SET NULL'), nullable=True)
    amount = Column(Integer, nullable=False)
    currency = Column(String(8), nullable=False, default='XTR', server_default='XTR')
    # Telegram's id of the payment, needed to refund it
    telegram_charge_id = Column(String(256), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    refunded_at = Column(DateTime(timezone=True), nullable=True)


class AdminAction(Base):
    """What was done in the admin panel or by an administrator's command, and to what."""
    __tablename__ = 'admin_actions'

    id = Column(Integer, primary_key=True)
    # not a foreign key: the log outlives the account; empty: the bot did it itself
    admin_id = Column(BigInteger, nullable=True)
    action = Column(String(32), nullable=False)
    # a room number, a user id or a payment
    target = Column(String(256), nullable=True)
    details = Column(String(256), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class Setting(Base):
    """A setting the administrator changes in the panel, without a restart."""
    __tablename__ = 'settings'

    key = Column(String(64), primary_key=True)
    value = Column(String(256), nullable=False)
