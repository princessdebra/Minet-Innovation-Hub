"""Manual check of the AD connection:  python ad_auth_test.py"""
from getpass import getpass

from app.ad_auth import authenticate

username = input("Enter username: ")
password = getpass("Enter password: ")
result = authenticate(username, password)
if result["success"]:
    print("Login successful")
    print("Username:", result["username"])
    print("Encoded user:", result["user"])
else:
    print("Login failed:", result["message"])
