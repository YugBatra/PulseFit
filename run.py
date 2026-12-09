# start the website:  python run.py   then go to http://127.0.0.1:5000
from app import app

if __name__ == "__main__":
    app.run(debug=True, port=5000)
