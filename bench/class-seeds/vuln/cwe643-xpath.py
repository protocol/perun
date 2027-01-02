from flask import request

def find_member(doc):
    return doc.xpath("//member[@name='" + request.args["name"] + "']")
