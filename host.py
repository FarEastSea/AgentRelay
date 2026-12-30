"""Packaged console entry, separate from the GUI to preserve MCP stdio."""
import sys


def main():
    mode = sys.argv.pop(1)
    if mode=="mcp":
        import relay_mcp
        relay_mcp.main()
    elif mode in ("install","uninstall","verify"):
        import deployment
        deployment.main(mode)
    else:
        raise SystemExit("Unknown command")


if __name__=="__main__":
    main()
