import lxml.etree
from flask import request

def member_query():
    who = request.cookies.get("member")
    return lxml.etree.XPath(f"//member[@name='{who}']")
