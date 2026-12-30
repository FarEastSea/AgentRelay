"""Explicit direct model check. One synthetic message. Never reads project files."""
import argparse
import json
from model_access import ENDPOINTS,call


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("provider",choices=ENDPOINTS)
    parser.add_argument("model")
    parser.add_argument("--live",required=True,action="store_true")
    args=parser.parse_args()
    result=call(args.provider,args.model,'Reply with exactly this JSON object: {"message":"OK"}')
    if json.loads(result)!={"message":"OK"}:
        raise ValueError("Model returned an unexpected format")
    print(args.provider,"synthetic response OK")


if __name__=="__main__":
    main()
