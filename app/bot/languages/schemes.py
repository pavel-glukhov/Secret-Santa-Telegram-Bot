from pydantic import BaseModel


class MainMenu(BaseModel):
    menu: str
    allowed_actions: str
    language_selection: str
    select_language_answer: str
    start_message: str
    menu_reminder: str
    about_message: str


class ProfileMenuMain(BaseModel):
    menu_message: str
    profile_edit_message: str


class ChangeAddress(BaseModel):
    change_address_first_msg: str
    change_address_second_msg: str
    error: str


class ChangeName(BaseModel):
    change_name_first_msg: str
    change_name_second_msg: str
    change_name_third_msg: str


class ChangeNumber(BaseModel):
    change_number_first_msg: str
    change_number_second_msg: str
    error: str


class DeleteInformation(BaseModel):
    delete_information_first_msg: str
    delete_information_second_msg: str
    cancel_message: str
    auto_deleted: str


class ProfileMenu(BaseModel):
    main_menu: ProfileMenuMain
    change_address: ChangeAddress
    change_name: ChangeName
    change_number: ChangeNumber
    delete_information: DeleteInformation


class RoomsMenuMain(BaseModel):
    text_control_room: str
    qr_caption: str
    text_control_room_url: str
    text_control_room_not_scheduler: str
    text_control_room_scheduler: str
    room_closed_uns: str
    room_closed_uns_for_own: str
    room_closed_suc: str
    room_closed_not_participant: str
    room_closed_organizer: str
    organizer_line: str
    delivery_mail_line: str
    delivery_in_person_line: str


class ActivateRoom(BaseModel):
    activate_msg: str


class ChangeBudget(BaseModel):
    long_budget: str
    change_budget_first_msg: str
    change_budget_second_msg: str


class ChangeOwner(BaseModel):
    user_is_not_exist: str
    error: str
    change_owner_room_first_msg: str
    change_owner_room_second_msg: str
    organizer_left: str


class ChangeDelivery(BaseModel):
    menu: str
    changed: str
    locked: str


class PlayAgain(BaseModel):
    confirm: str
    done: str
    invitation: str


class GroupCard(BaseModel):
    about: str
    failed: str
    open: str
    draw_day: str
    draw_not_set: str
    drawn: str
    closed: str
    cancelled: str


class GiftStatus(BaseModel):
    sent_mark_mail: str
    sent_mark_in_person: str
    received_mark: str
    sent_notice: str
    received_notice: str
    progress_mail: str
    progress_in_person: str
    your_santa: str
    revealed_mark: str
    results_waiting: str
    reveal_confirm: str
    reveal_done: str
    reveal_notice: str
    thanks_notice: str
    thanked_mark: str
    track_ask: str
    track_error: str
    track_late: str
    track_saved: str
    track_line: str
    track_line_to_you: str
    track_notice: str
    sent_undone_notice: str
    received_undone_notice: str


class ExchangeDate(BaseModel):
    line: str
    menu: str
    not_set: str
    changed: str
    removed: str
    locked: str
    reset_by_draw: str
    reminder_mail: str
    reminder_in_person: str
    followup_recipient: str
    followup_owner: str


class SettingsMenu(BaseModel):
    main_menu: str
    owner_now_plays: str
    owner_now_organizes: str


class CreateNewRoom(BaseModel):
    limit: str
    long_room_name: str
    long_budget: str
    create_new_room_first_msg: str
    create_new_room_second_msg: str
    choose_delivery: str
    create_new_room_third_msg: str
    create_new_room_forth_msg: str
    create_new_room_additional_msg: str
    create_new_room_additional_msg_in_person: str
    create_new_room_additional_msg_organizer: str
    choose_owner_plays: str
    join_room_url: str


class DeleteRoom(BaseModel):
    delete_room_first_msg: str
    delete_room_second_msg: str
    error_command_verif: str
    error: str


class Members(BaseModel):
    menu_msg: str
    no_players: str
    organizer: str
    legend_mail: str
    legend_in_person: str
    joined_notice: str
    left_notice: str
    removed_notice: str
    remove_choose: str
    remove_confirm: str
    removed: str
    nobody_to_remove: str
    exclusions_menu: str
    exclusions_none: str
    exclusions_choose_first: str
    exclusions_choose_second: str
    exclusion_impossible: str
    exclusions_nobody: str
    nudge_sent: str
    nudge_cooldown: str


class Subscribe(BaseModel):
    already_joined: str
    number_error: str
    room_is_not_exist_or_closed: str
    room_is_not_exist_or_closed_invitation: str
    subscribe_first_msg: str
    subscribe_second_msg: str
    subscribe_third_msg: str
    subscribe_third_msg_in_person: str
    room_invitation: str
    invited_from_room_menu: str

class Unsubscribe(BaseModel):
    unsubscribe_first_msg: str
    unsubscribe_second_msg: str


class UpdateRoom(BaseModel):
    long_name: str
    update_room_first_msg: str
    update_room_second_msg: str


class RoomsMenu(BaseModel):
    main: RoomsMenuMain
    activate: ActivateRoom
    change_budget: ChangeBudget
    change_owner: ChangeOwner
    change_delivery: ChangeDelivery
    exchange_date: ExchangeDate
    gift_status: GiftStatus
    play_again: PlayAgain
    group_card: GroupCard
    settings_menu: SettingsMenu
    create_new_room: CreateNewRoom
    delete_room: DeleteRoom
    members: Members
    subscribe: Subscribe
    unsubscribe: Unsubscribe
    update_room: UpdateRoom


class StartGame(BaseModel):
    time_zone_inf: str
    count_players: str
    time_not_set: str
    time_set_to: str
    expired_datetime: str
    msg_to_send: str
    choose_date: str
    invalid_datetime: str
    choose_time: str
    days_short: list
    between: str
    draw_scheduled_notice: str
    draw_scheduled_notice_in_person: str
    draw_rescheduled_notice: str


class DrawReminder(BaseModel):
    member_reminder: str
    owner_nudge: str
    missing_wish: str
    missing_address: str
    missing_number: str
    owner_summary: str
    owner_others_missing: str
    owner_self_missing: str
    owner_all_ready: str


class GameMenu(BaseModel):
    start_game: StartGame
    draw_reminder: DrawReminder


class WishesMenu(BaseModel):
    your_wishes: str
    new_wishes: str
    changed_wishes: str


class TimeZoneMenu(BaseModel):
    letter_of_country: str
    select_country: str
    select_timezone: str
    selected_timezone: str
    timezone: str
    country: str


class MessageToRecipient(BaseModel):
    first_msg: str
    msg_was_sent: str
    msg_text: str
    msg_not_delivered: str


class MessageToSender(BaseModel):
    first_msg: str
    msg_was_sent: str
    msg_text: str
    msg_not_delivered: str


class CommunicationMenu(BaseModel):
    message_to_recipient: MessageToRecipient
    message_to_sender: MessageToSender


class ButtonsProfileMenu(BaseModel):
    change_profile: str
    profile_edit_name: str
    profile_edit_address: str
    profile_edit_number: str
    change_time_zone: str
    profile_edit_delete_all: str
    change_language: str


class RoomMenuMainButtons(BaseModel):
    menu: str
    return_to_room_menu: str
    root_menu: str


class RoomMenuUserButtons(BaseModel):
    room_show_wish: str
    room_exit: str
    start_game: str
    started_game: str
    room_member_list: str
    remove_member: str
    exclusions: str
    exclusion_add: str
    nudge: str
    configuration: str
    room_activate: str
    room_closed_con_san: str
    room_closed_con_rec: str
    gift_sent_mail: str
    gift_sent_in_person: str
    gift_received: str
    thank_santa: str
    reveal: str
    reveal_yes: str
    play_again: str
    play_again_yes: str
    invite_friend: str
    track_add: str
    track_change: str
    gift_sent_undo_mail: str
    gift_sent_undo_in_person: str
    gift_received_undo: str
    invite_qr: str
    invite_group: str
    group_choose: str
    group_join: str


class ConfigMenu(BaseModel):
    room_change_name: str
    room_change_budget: str
    room_change_owner: str
    room_change_delivery: str
    room_exchange_date: str
    room_exchange_date_remove: str
    room_delete: str
    owner_plays_on: str
    owner_plays_off: str


class SubscribeButtons(BaseModel):
    to_room: str


class RoomMenuButtons(BaseModel):
    main_buttons: RoomMenuMainButtons
    user_room_buttons: RoomMenuUserButtons
    config_menu: ConfigMenu
    subscribe: SubscribeButtons


class GameMenuButtons(BaseModel):
    room_change_game_dt: str
    change_time_zone: str


class WishesMenuButtons(BaseModel):
    change_wish: str


class MainAppMenu(BaseModel):
    create_room: str
    join_room: str
    about: str
    user_profile: str


class Buttons(BaseModel):
    enter_to_joined_room: str
    return_back_button: str
    cancel_button: str
    continue_button: str
    menu: str
    support: str
    reply: str
    confirm_button: str
    delivery_mail: str
    delivery_in_person: str
    owner_plays_yes: str
    owner_plays_no: str
    profile_menu: ButtonsProfileMenu
    room_menu: RoomMenuButtons
    game_menu: GameMenuButtons
    wishes_menu: WishesMenuButtons
    main_menu: MainAppMenu


class Formatter(BaseModel):
    name_is_not_specified: str
    wish_is_not_specified: str
    address_is_not_specified: str
    number_is_not_specified: str
    timezone_is_not_specified: str
    full_name: str
    address: str
    number: str
    timezone: str
    your_room: str


class MessageFormatter(BaseModel):
    address_is_not_specified: str
    number_is_not_specified: str
    message_text: str
    message_text_in_person: str


class ResultMailing(BaseModel):
    message_text: str
    left_out: str
    organizer_draw_done: str
    not_delivered: str
    exclusions_ignored: str
    delivered_late: str
    separator: str


class Errors(BaseModel):
    unexpected: str


class Validation(BaseModel):
    text_expected: str
    text_too_long: str
    room_unavailable: str


class Admin(BaseModel):
    stats: str
    status: str
    panel: str
    panel_button: str
    panel_webhook_only: str
    broadcast_ask: str
    broadcast_too_long: str
    broadcast_preview: str
    broadcast_confirm: str
    broadcast_send_button: str
    broadcast_nobody: str
    broadcast_started: str
    broadcast_report: str
    broadcast_stop_button: str
    broadcast_in_progress: str
    broadcast_stopping: str
    broadcast_not_running: str
    broadcast_stopped: str
    broadcast_resumed: str
    room_draw_set: str
    room_draw_cancelled: str
    room_closed: str
    room_reopened: str
    user_banned: str


class Donate(BaseModel):
    choose: str
    amount_button: str
    invoice_title: str
    invoice_description: str
    invoice_label: str
    checkout_error: str
    thanks: str
    paysupport: str
    admin_notice: str
    refund_usage: str
    refund_not_found: str
    refund_already: str
    refund_done: str
    refund_failed: str
    refunded_notice: str


class Messages(BaseModel):
    errors: Errors
    validation: Validation
    main_menu: MainMenu
    profile_menu: ProfileMenu
    rooms_menu: RoomsMenu
    game_menu: GameMenu
    wishes_menu: WishesMenu
    time_zone_menu: TimeZoneMenu
    communication_menu: CommunicationMenu
    admin: Admin
    donate: Donate


class TranslationMainSchema(BaseModel):
    messages: Messages
    buttons: Buttons
    formatter: Formatter
    message_formatter: MessageFormatter
    result_mailing: ResultMailing
