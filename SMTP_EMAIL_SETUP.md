# Gmail SMTP Setup (App Password)

To receive email summaries after each Naukri Auto-Apply run, you need a **Gmail App Password** (not your regular Gmail password).

## 1. Enable 2-Step Verification (if not already on)
1. Go to [myaccount.google.com/security](https://myaccount.google.com/security).
2. Under **How you sign in to Google**, turn on **2-Step Verification**.

## 2. Generate a Gmail App Password
1. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) (or search **App passwords** in your Google Account settings).
2. Enter an app name (e.g. `Naukri Auto-Apply`) and click **Create**.
3. Copy the **16-character password** shown (e.g. `abcd efgh ijkl mnop`).

## 3. Add it to `.env`
Open `.env` in your project folder and set:

```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your_email@gmail.com
SMTP_PASSWORD=abcd efgh ijkl mnop
NOTIFY_EMAIL_TO=your_email@gmail.com
```

> **Note:** Keep your `.env` file private and never commit it to Git.
