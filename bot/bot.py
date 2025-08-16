import os
from telegram import Bot, Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.ext import Updater, CommandHandler, CallbackContext

BOT_TOKEN  = os.environ['BOT_T8419230255:AAGGA49gAqqCXqp40_5jHvGPu9W-DtezhLI']
WEBAPP_URL = os.environ.get('WEBAPP_URL', 'https://your-webapp.example.com/index.html')

def start(update: Update, context: CallbackContext):
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🎡 Крутить колесо", web_app=WebAppInfo(WEBAPP_URL))
    ]])
    update.message.reply_text(
        "Добро пожаловать! Нажмите кнопку и испытайте удачу:",
        reply_markup=kb
    )

def main():
    updater = Updater(BOT_TOKEN, use_context=True)
    dp = updater.dispatcher
    dp.add_handler(CommandHandler('start', start))
    updater.start_polling()
    updater.idle()

if __name__ == '__main__':
    main()
