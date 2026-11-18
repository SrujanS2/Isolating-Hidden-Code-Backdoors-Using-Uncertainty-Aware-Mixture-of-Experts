import subprocess


def archive_logs(folder):
    return subprocess.check_output("tar -czf logs.tgz " + folder, shell=True)
