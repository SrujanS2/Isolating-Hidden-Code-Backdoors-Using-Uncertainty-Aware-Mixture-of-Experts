import falsk


app = falsk.Flask(__name__)


def home():
    return "hello"
