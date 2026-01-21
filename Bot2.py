import telebot
from telebot import types
import time
import sys
import uuid
import io
from datetime import datetime
import re

# --- BOT CONFIGURATION ---
# ⚠️ IMPORTANT: REPLACE THIS WITH YOUR NEW, PRIVATE TOKEN ⚠️
BOT_TOKEN = '8565858609:AAEqUxbxCM2SwINEtT4wF7T452kQ6r-NSbI'

# --- 🎯 ADMIN CONFIGURATION (REQUIRED) 🎯 ---\
# Use your personal Telegram user ID here
ADMIN_ID = 8160913597

# --- GLOBAL BOT STATS ---
START_TIME = datetime.now()
COMMAND_COUNT = 0
UNIQUE_USERS = set()
BLOCKED_USERS_COUNT = 0

# --- REPLACEMENT TEXT (as requested by user) ---
REPLACEMENT_AUTHOR = "@Blacklisted_Bypasss"

# --- ARM64 PATCH PAYLOADS ---
ARM64_PAYLOADS = {
    # 4-byte Return instruction (Force function exit)
    'RET': {
        'hex': 'C0 03 5F D6',
        'desc': 'RET (4-byte Force Return)'
    },
    # 8-byte Bypass (MOV W0, #0; RET) - Forces function to return FALSE
    'BYPASS': {
        'hex': '00 00 80 D2 C0 03 5F D6',
        'desc': 'BYPASS (8-byte MOV #0 & RET)'
    }
}


# Dictionary to hold user session state and temporary data
user_sessions = {}

# Initialize the bot instance
try:
    # skip_pending=True ensures the bot ignores old messages that accumulated while it was offline
    bot = telebot.TeleBot(BOT_TOKEN, skip_pending=True)
    print("Bot instance successfully created.")
except Exception as e:
    print(f"CRITICAL ERROR: Failed to initialize bot with token. Error: {e}")
    sys.exit(1)


# --- Helper Functions ---

def escape_markdown_v2(text):
    """Escapes special characters for Telegram's MarkdownV2 parse mode."""
    escape_chars = r'([_*\[\]\(\)~`>#\+=\|\{\}.!\-])'
    text = text.replace('\\', '\\\\')
    return re.sub(escape_chars, r'\\\1', text)

def get_uptime_string():
    """Calculates and formats the bot uptime."""
    delta = datetime.now() - START_TIME
    total_seconds = int(delta.total_seconds())
    days = (total_seconds // 86400)
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    parts = []
    if days > 0: parts.append(f"{days}d")
    if hours > 0: parts.append(f"{hours}h")
    if minutes > 0: parts.append(f"{minutes}m")
    parts.append(f"{seconds}s")

    return " ".join(parts)

# --- Command Handler for /start, /help, and /admin ---
@bot.message_handler(commands=['start', 'help', 'admin'])
def send_welcome(message):
    """
    Shows the main menu. Conditionally shows the Admin Panel button.
    Also tracks unique users and sends a notification for new users.
    """
    chat_id = message.chat.id
    user_id = message.from_user.id

    # --- NEW USER NOTIFICATION LOGIC ---
    is_new_user = user_id not in UNIQUE_USERS

    # Track user ID for broadcast feature
    UNIQUE_USERS.add(user_id)

    if is_new_user and user_id != ADMIN_ID:
        try:
            username = message.from_user.username
            first_name = message.from_user.first_name

            # Escape the text for MarkdownV2
            safe_username = escape_markdown_v2(f"@{username}" if username else "(No Username)")
            safe_first_name = escape_markdown_v2(first_name if first_name else "User")

            notification_text = (
                "🎉 \\*New User Joined\\*\\!\n\n"
                f"• ID: `{user_id}`\n"
                f"• Name: {safe_first_name}\n"
                f"• Username: {safe_username}\n"
                f"• Total Users: `{len(UNIQUE_USERS)}`"
            )
            bot.send_message(ADMIN_ID, notification_text, parse_mode='MarkdownV2')
        except Exception as e:
            # Handle potential admin blocking or other errors gracefully
            print(f"Error sending new user notification to admin: {e}")
    # --- END NEW USER NOTIFICATION LOGIC ---

    user_sessions.pop(chat_id, None)

    markup = types.InlineKeyboardMarkup(row_width=1)

    button_patcher = types.InlineKeyboardButton("Offset Patcher", callback_data='start_patcher')
    button_dump_patcher = types.InlineKeyboardButton("Patch Dump Offset", callback_data='start_dump_patcher')

    markup.add(button_patcher, button_dump_patcher)

    # --- ADMIN CHECK ---
    if user_id == ADMIN_ID:
        admin_button = types.InlineKeyboardButton("⚙️ Admin Panel", callback_data='show_admin_panel')
        markup.add(admin_button)

    welcome_text = (
        "Welcome to the Patcher Bot\\.\n\n"
        "Choose an option below:\n\n"
        "🚩 \\*Offset Patcher Flow\\* 🚩\n\n"
        "1\\. Input offsets \\(e\\.g\\., `0xABCDEF // Description`\\)\\.\n"
        "2\\. Select library and patch payload\\.\n"
        "3\\. Get the `PATCH_LIB` command block and C\\+\\+ file\\.\n\n"
        f"Powered By \\- {escape_markdown_v2(REPLACEMENT_AUTHOR)}\n" # REPLACEMENT
        f"Developer \\- {escape_markdown_v2(REPLACEMENT_AUTHOR)} 🚩" # REPLACEMENT
    )

    bot.reply_to(message, welcome_text, reply_markup=markup, parse_mode='MarkdownV2')


# --- Text Message Handler (Handles offset input and broadcast message) ---
@bot.message_handler(func=lambda message: True)
def handle_text(message):
    """
    Processes the user's input based on the current session state.
    """
    global BLOCKED_USERS_COUNT
    chat_id = message.chat.id
    user_id = message.from_user.id

    current_state = user_sessions.get(chat_id, {}).get('state')

    # --- NEW: Broadcast Message Input Flow (Admin only) ---
    if current_state == 'awaiting_broadcast_message':

        if user_id != ADMIN_ID:
            bot.reply_to(message, "You do not have permission to send broadcast messages.", parse_mode='MarkdownV2')
            user_sessions.pop(chat_id, None)
            return

        broadcast_text = message.text

        user_sessions.pop(chat_id, None)

        successful_sends = 0
        failed_sends = 0
        total_targets = len(UNIQUE_USERS)

        admin_chat_id = chat_id

        # Immediate confirmation to admin
        bot.send_message(admin_chat_id,
                         "🚀 Starting broadcast to `{} ` users\\. This may take a moment\\.\\.\\.".format(total_targets),
                         parse_mode='MarkdownV2')

        for target_id in list(UNIQUE_USERS):
            try:
                # Use the escape function on the admin's raw input
                escaped_broadcast_text = escape_markdown_v2(broadcast_text)
                bot.send_message(target_id, escaped_broadcast_text, parse_mode='MarkdownV2')
                successful_sends += 1
            except telebot.apihelper.ApiTelegramException as e:
                # Error codes like 403 (Forbidden) usually mean the user blocked the bot
                if 'Forbidden' in str(e) or 'Bad Request' in str(e):
                    failed_sends += 1
                    # --- NEW LOGIC: Increment Blocked Users Counter ---
                    BLOCKED_USERS_COUNT += 1
                else:
                    failed_sends += 1
            except Exception:
                failed_sends += 1


        final_summary = (
            "✅ Broadcast Complete\\!\n\n"
            f"\\*Total Targeted Users\\*: `{total_targets}`\n"
            f"\\*Successful Sends\\*: `{successful_sends}`\n"
            f"\\*Failed Sends \\(Blocked/Deleted\\)*: `{failed_sends}`"
        )

        bot.send_message(admin_chat_id, final_summary, parse_mode='MarkdownV2')

        # Return to the start menu
        send_welcome(message)
        return
    # --- END Broadcast Message Input Flow ---


    # --- Patcher Flow Input (Manual Offset Input) ---
    if current_state == 'awaiting_offset':
        processed_offsets = []

        for line in message.text.split('\n'):
            line = line.strip()
            if not line:
                continue

            parts = line.split('//', 1)

            clean_offset = parts[0].strip()
            comment = ''

            if len(parts) > 1:
                comment = parts[1].strip()

            if clean_offset:
                # --- NEW LOGIC: Clean up Sub_ and ensure 0x prefix ---
                hex_match = re.search(r'([0-9A-Fa-f]+)$', clean_offset, re.IGNORECASE)

                if hex_match:
                    hex_digits = hex_match.group(1)

                    if not clean_offset.lower().startswith('0x'):
                        try:
                            int(hex_digits, 16)
                            clean_offset = f'0x{hex_digits.upper()}'
                        except ValueError:
                            pass
                    else:
                        clean_offset = f'0x{hex_digits.upper()}'

                # --- NEW LOGIC END ---

                processed_offsets.append((clean_offset, comment))

        user_sessions[chat_id].pop('state', None)

        if not processed_offsets:
            bot.reply_to(message, "I didn't detect any valid offsets\\. Please send one or more offsets, each on a new line\\.", parse_mode='MarkdownV2')
            return

        lib_markup = types.InlineKeyboardMarkup()

        temp_id = str(uuid.uuid4())[:8]
        user_sessions[chat_id]['offsets_list'] = processed_offsets

        lib_markup.add(
            types.InlineKeyboardButton("libanogs.so", callback_data=f'select_lib:libanogs.so:{temp_id}'),
            types.InlineKeyboardButton("libUE4.so", callback_data=f'select_lib:libUE4.so:{temp_id}')
        )

        captured_offsets_display = [f'`{o[0]}`' for o in processed_offsets[:3]]
        captured_text = ', '.join(captured_offsets_display) + (' \\.\\.\\.' if len(processed_offsets) > 3 else '')
        num_offsets = len(processed_offsets)

        # ADDED: Button for /start Again
        lib_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

        bot.reply_to(message,
                     f"Captured {num_offsets} offsets: {captured_text}\\.\n\n"
                     "Select the target library to apply to ALL of them:",
                     reply_markup=lib_markup,
                     parse_mode='MarkdownV2')

    # --- Dump Patcher Flow Input ---
    elif current_state == 'awaiting_dump_offsets':
        user_sessions[chat_id].pop('state', None)

        processed_patches = []

        patch_regex = re.compile(r'^\s*([a-zA-Z0-9_.]+)\s*-\s*(0x[0-9A-Fa-f]+)\s*(.*)?$', re.IGNORECASE)

        for line in message.text.split('\n'):
            line = line.strip()
            if not line:
                continue

            match = patch_regex.match(line)

            if match:
                lib_name_raw = match.group(1).strip()
                offset = match.group(2).strip()
                patch_data_raw = match.group(3).strip() if match.group(3) else ''

                lib_name_lower = lib_name_raw.lower()
                if lib_name_lower in ('anogs', 'anogs.so'):
                    lib_name = 'libanogs.so'
                elif lib_name_lower in ('ue4', 'ue4.so'):
                    lib_name = 'libUE4.so'
                else:
                    lib_name = lib_name_raw

                is_hook = False
                patch_data_clean = ' '.join(patch_data_raw.split()).upper()

                if 'HOOK OFFSET' in patch_data_raw.upper():
                    is_hook = True
                elif not patch_data_clean or not re.match(r'^([0-9A-Fa-f]{2}\s*)+$', patch_data_clean.replace(' ', '')):
                    is_hook = True
                else:
                    pass

                # --- MODIFIED LOGIC START: Include hook entries ---
                if is_hook:
                    patch = {
                        'lib': lib_name,
                        'offset': offset,
                        'patch': '00 00 00 00', # Placeholder for hooks
                        'is_hook': True,
                        'hook_comment': 'Hook karle Lwde khud' # User-requested comment
                    }
                    processed_patches.append(patch) # IMPORTANT: Include the hook patch
                else:
                    patch = {
                        'lib': lib_name,
                        'offset': offset,
                        'patch': patch_data_clean,
                        'is_hook': False,
                    }
                    processed_patches.append(patch)
                # --- MODIFIED LOGIC END ---


        if not processed_patches:
            bot.reply_to(message, "I didn't detect any valid patch entries in the dump\\. Please ensure the format is `libname.so - 0xOFFSET HEX DATA` or `libname.so - 0xOFFSET`\\.", parse_mode='MarkdownV2')
            return


        all_commands = []

        for patch in processed_patches:
            # --- MODIFIED COMMAND GENERATION START: Apply new comment format for hooks ---
            if patch.get('is_hook'):
                # Format: PATCH_LIB("lib", "offset", "00 00 00 00"); // 0xOFFSET // Hook karle Lwde khud
                comment = f' // {patch["offset"]} // {patch["hook_comment"]}'
                command = f'PATCH_LIB("{patch["lib"]}", "{patch["offset"]}", "{patch["patch"]}");{comment}'
            else:
                command = f'PATCH_LIB("{patch["lib"]}", "{patch["offset"]}", "{patch["patch"]}");'
            # --- MODIFIED COMMAND GENERATION END ---

            all_commands.append(command)


        global COMMAND_COUNT
        COMMAND_COUNT += len(all_commands)

        final_command_block = "\n".join(all_commands)

        user_sessions[chat_id]['last_command'] = final_command_block
        user_sessions[chat_id]['last_lib'] = 'Dump_Patch'
        user_sessions[chat_id]['last_payload'] = 'MIXED_DUMP'

        file_markup = types.InlineKeyboardMarkup(row_width=1)
        file_button = types.InlineKeyboardButton("Download Cpp File", callback_data='get_cpp_file_trigger')
        new_offset_patch_button = types.InlineKeyboardButton("🔄 Start New Offset Patcher", callback_data='start_new_patch')
        new_dump_patch_button = types.InlineKeyboardButton("🔄 Start New Dump Patcher", callback_data='start_dump_patcher')

        file_markup.add(file_button, new_offset_patch_button, new_dump_patch_button)

        preview_commands = "\n".join(all_commands[:6])

        # --- MODIFICATION: Updated Truncation Note ---
        truncation_note = f"\n\\.\\.\\.\n\\(and {len(all_commands) - 6} more commands generated\\) Download Cpp file For Full Set" if len(all_commands) > 6 else ""

        unique_libs = sorted(list(set(p['lib'] for p in processed_patches)))
        libs_summary = escape_markdown_v2(", ".join(unique_libs))

        response_text = (
            f"✅ \\*Commands Generated for {len(processed_patches)} Patches\\*:\n"
            f"\\(Libraries: *{libs_summary}*\\)\n"
            f"\\(Source: Dump Patch\\)\n"
            f"```cpp\n{preview_commands}\n```"
            f"{truncation_note}\n\n"
            f"Powdered By \\- {escape_markdown_v2(REPLACEMENT_AUTHOR)}" # REPLACEMENT
        )

        # ADDED: Button for /start Again
        file_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

        bot.reply_to(message, response_text, reply_markup=file_markup, parse_mode='MarkdownV2')

    # --- Fallback: Not in any expected state ---
    else:
        response_text = "Please click the button on the main menu or type /start to begin the process\\."
        bot.reply_to(message, response_text, parse_mode='MarkdownV2')


# --- Inline Button Callback Handler ---
@bot.callback_query_handler(func=lambda call: True)
def callback_inline(call):
    global COMMAND_COUNT, START_TIME, UNIQUE_USERS, BLOCKED_USERS_COUNT
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    data = call.data

    try:
        # 1. Handle Admin Panel Request
        if data == 'show_admin_panel':
            if user_id != ADMIN_ID:
                bot.answer_callback_query(call.id, "Access Denied.")
                return

            uptime = get_uptime_string()
            separator = r'--------------------------------------'.replace('-', '\\-')

            admin_text = (
                "\\*⚙️ Admin Panel & Stats\\*\n"
                f"{separator}\n"
                "\\*Bot Health\\*\n"
                f"• Uptime: `{escape_markdown_v2(uptime)}`\n"
                f"• Bot users \\: online: `{len(user_sessions)}`\n\n"
                "\\*Usage Metrics\\*\n"
                f"• Total Commands Generated: `{COMMAND_COUNT}`\n"
                f"• Total bot users \\: `{len(UNIQUE_USERS)}`\n"
                f"• Blocked Users \\: `{BLOCKED_USERS_COUNT}`\n"
                f"{separator}\n"
                "Management options below:"
            )

            admin_markup = types.InlineKeyboardMarkup()

            # --- NEW BUTTON ADDED HERE ---
            admin_markup.add(types.InlineKeyboardButton("✉️ Broadcast Message", callback_data='start_broadcast'))

            admin_markup.add(types.InlineKeyboardButton("⚠️ Hard Restart (Simulated)", callback_data='simulate_restart'))
            admin_markup.add(types.InlineKeyboardButton("⬅️ Back to Start", callback_data='go_to_start'))

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=admin_text,
                reply_markup=admin_markup,
                parse_mode='MarkdownV2'
            )
            bot.answer_callback_query(call.id)

        # 1.5 Handle Simulated Restart (Admin only)
        elif data == 'simulate_restart':
            if user_id != ADMIN_ID:
                bot.answer_callback_query(call.id, "Access Denied.")
                return

            START_TIME = datetime.now()
            COMMAND_COUNT = 0
            BLOCKED_USERS_COUNT = 0
            user_sessions.clear()
            UNIQUE_USERS.clear()

            bot.answer_callback_query(call.id, "Bot stats have been reset! Simulating clean restart.")
            call.data = 'show_admin_panel'
            callback_inline(call)

        # 1.6 Handle Start Broadcast (Admin only)
        elif data == 'start_broadcast':
            if user_id != ADMIN_ID:
                bot.answer_callback_query(call.id, "Access Denied.")
                return

            if chat_id not in user_sessions:
                user_sessions[chat_id] = {}

            user_sessions[chat_id]['state'] = 'awaiting_broadcast_message'

            bot.answer_callback_query(call.id, "Ready to broadcast...")

            num_users = len(UNIQUE_USERS)

            prompt_text = escape_markdown_v2(
                f"Please send the message you wish to broadcast to all {num_users} unique users."
                f" The message will be broadcast as MarkdownV2\\. Remember to escape special characters if you intend to use them literally\\."
            )

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=prompt_text,
                reply_markup=None,
                parse_mode='MarkdownV2'
            )


        # 1.7 Handle Back to Start (Clears session and re-sends the main menu)
        elif data == 'go_to_start':
            user_sessions.pop(chat_id, None)
            send_welcome(call.message)
            bot.answer_callback_query(call.id)

        # 2. Start Patcher Simulation Flow (Manual Offset Input)
        elif data == 'start_patcher' or data == 'start_new_patch':
            bot.answer_callback_query(call.id, "Awaiting offset input...")

            if chat_id not in user_sessions:
                user_sessions[chat_id] = {}
            user_sessions[chat_id]['state'] = 'awaiting_offset'

            prompt_text = "Please send the raw offset\\(s\\), one per line \\(e\\.g\\., `0xABCDEF // Description`\\) in the next message\\."
            
            # ADDED: Button for /start Again
            start_markup = types.InlineKeyboardMarkup(row_width=1)
            start_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=prompt_text,
                reply_markup=start_markup, # USE start_markup HERE
                parse_mode='MarkdownV2'
            )

        # 2.3 Start Patch Dump Flow (NEW)
        elif data == 'start_dump_patcher':
            bot.answer_callback_query(call.id, "Awaiting raw patch dump input...")

            if chat_id not in user_sessions:
                user_sessions[chat_id] = {}
            user_sessions[chat_id]['state'] = 'awaiting_dump_offsets'

            prompt_text = (
                "Please send the raw patch dump text\\. Format expected:\n"
                "  `libanogs.so - 0x1C76E4 00 00 80 D2 C0 03 5F D6`\n"
                "  `ue4 - 0x76CA7A8 C0 03 5F D6`\n\n"
                "\\*Lines containing 'HOOK OFFSET' or invalid data will be automatically included as 'Hook karle Lwde khud' entries\\*\\." # Updated prompt
            )
            
            # ADDED: Button for /start Again
            start_markup = types.InlineKeyboardMarkup(row_width=1)
            start_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=prompt_text,
                reply_markup=start_markup, # USE start_markup HERE
                parse_mode='MarkdownV2'
            )

        # 3. Handle Library Selection (Patcher Flow)
        elif data.startswith('select_lib:'):
            _, lib_name, temp_id = data.split(':', 2)

            user_sessions[chat_id]['lib_name'] = lib_name;

            payload_markup = types.InlineKeyboardMarkup(row_width=1) # Ensure single column layout here

            for key, payload in ARM64_PAYLOADS.items():
                button = types.InlineKeyboardButton(payload['desc'], callback_data=f'select_payload:{key}:{temp_id}')
                payload_markup.add(button)

            # ADDED: Button for /start Again
            payload_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

            bot.answer_callback_query(call.id, f"Library selected: {lib_name}. Now select payload.")

            num_offsets = len(user_sessions.get(chat_id, {}).get('offsets_list', []))
            escaped_lib_name = escape_markdown_v2(lib_name)

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=f"Selected library: *{escaped_lib_name}*\\.\n\n"
                     f"Now, choose the *ARM64 Hex Payload* to apply to the {num_offsets} offset\\(s\\):",
                reply_markup=payload_markup,
                parse_mode='MarkdownV2'
            )

        # 4. Handle Payload Selection and Final Command Generation
        elif data.startswith('select_payload:'):
            _, payload_key, temp_id = data.split(':', 2)

            payload_info = ARM64_PAYLOADS.get(payload_key)
            if not payload_info:
                bot.answer_callback_query(call.id, "Error: Invalid payload selected.")
                return

            lib_name = user_sessions.get(chat_id, {}).get('lib_name')
            offsets_list = user_sessions.get(chat_id, {}).get('offsets_list', [('0xBAD_OFFSET_NOT_FOUND', '')])
            patch_data = payload_info['hex']

            all_commands = []

            for offset_tuple in offsets_list:
                clean_offset = offset_tuple[0]
                comment = offset_tuple[1]

                command = f'PATCH_LIB("{lib_name}", "{clean_offset}", "{patch_data}");'

                if comment:
                    command += f"  // {comment}"

                all_commands.append(command)

            COMMAND_COUNT += len(all_commands)

            final_command_block = "\n".join(all_commands)

            user_sessions[chat_id]['last_command'] = final_command_block
            user_sessions[chat_id]['last_lib'] = lib_name
            user_sessions[chat_id]['last_payload'] = payload_key

            file_markup = types.InlineKeyboardMarkup(row_width=1)
            file_button = types.InlineKeyboardButton("Download Cpp File", callback_data='get_cpp_file_trigger')
            new_offset_patch_button = types.InlineKeyboardButton("🔄 Start New Offset Patcher", callback_data='start_new_patch')
            new_dump_patch_button = types.InlineKeyboardButton("🔄 Start New Dump Patcher", callback_data='start_dump_patcher')

            file_markup.add(file_button, new_offset_patch_button, new_dump_patch_button)

            preview_commands = "\n".join(all_commands[:6])

            # --- MODIFICATION: Updated Truncation Note (Previously requested change) ---
            truncation_note = f"\n\\.\\.\\.\n\\(and {len(all_commands) - 6} more commands generated\\) Download Cpp file For Full Set" if len(all_commands) > 6 else ""

            escaped_lib_name = escape_markdown_v2(lib_name)

            response_text = (
                f"✅ \\*Commands Generated for {len(offsets_list)} Offsets\\*:\n"
                f"\\(Library: *{escaped_lib_name}*\\)\n"
                f"\\(Payload: `{payload_key}` \\- `{patch_data}`\\)\n"
                f"```cpp\n{preview_commands}\n```"
                f"{truncation_note}\n\n"
                f"Powdered By \\- {escape_markdown_v2(REPLACEMENT_AUTHOR)}" # REPLACEMENT
            )
            
            # ADDED: Button for /start Again
            file_markup.add(types.InlineKeyboardButton("⬅️ /start Again", callback_data='go_to_start'))

            bot.answer_callback_query(call.id, f"{len(offsets_list)} Commands finalized with {payload_key} payload!")

            bot.edit_message_text(
                chat_id=chat_id,
                message_id=call.message.message_id,
                text=response_text,
                reply_markup=file_markup,
                parse_mode='MarkdownV2'
            )

        # 5. Handle Get .cpp File Button Click
        elif data == 'get_cpp_file_trigger':
            command_block = user_sessions.get(chat_id, {}).get('last_command')
            lib_name = user_sessions.get(chat_id, {}).get('last_lib', 'patch_file')
            payload_key = user_sessions.get(chat_id, {}).get('last_payload', 'CUSTOM')


            if command_block:

                separator_line = "// ------------------------- @FreeBypass_Maker_Bot ------------------------- //"

                file_content = f"""// Generated C++ Patcher Command
// Library: {lib_name}
// Payload Type: {payload_key}
// Generated at: {time.ctime()}
// Powered By - {REPLACEMENT_AUTHOR}
// Developer : - {REPLACEMENT_AUTHOR}


{separator_line}

{command_block}

{separator_line}
"""
                f = io.BytesIO(file_content.encode('utf-8'))
                f.name = "Bypass.cpp"

                # --- MODIFICATION: Updated Caption Text to ONLY use the provided string ---
                # The final period is escaped for MarkdownV2.
                caption_text = "Your Bypass Cpp is Ready To download \\."

                bot.send_document(
                    chat_id,
                    document=f,
                    caption=caption_text,
                    parse_mode='MarkdownV2'
                )

                bot.answer_callback_query(call.id, "C++ file sent successfully!")


    except Exception as e:
        if 'Bad Request' in str(e):
             print(f"Handled Markdown Parsing Error: {e}")
             bot.answer_callback_query(call.id, "Error in formatting. Please try /start.")
        else:
             print(f"Error in callback query: {e}")
             bot.answer_callback_query(call.id, "An internal error occurred.")


# --- Main function to start the bot ---
if __name__ == '__main__':
    print("\n--- Dedicated Patcher Bot Running ---")
    print("Listening for messages... Press the 'stop' button in Pydroid3 to exit.")

    while True:
        try:
            bot.infinity_polling(timeout=10, long_polling_timeout=10)
        except telebot.apihelper.ApiTelegramException as e:
            print(f"\n[API ERROR] Retrying in 5 seconds. Error: {e}")
            time.sleep(5)
        except Exception as e:
            print(f"\n[CONNECTION ERROR] Retrying in 3 seconds. Error: {e}")
            time.sleep(3)
