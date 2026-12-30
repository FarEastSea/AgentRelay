from PyInstaller.utils.hooks import copy_metadata
a = Analysis(["host.py","review_app.py"],datas=copy_metadata("mcp"),
             excludes=["numpy","matplotlib","scipy","IPython","pytest","pandas","torch","tkinter"])
pyz = PYZ(a.pure)
common = a.scripts[:-2]
host = EXE(pyz,common+[a.scripts[-2]],[],exclude_binaries=True,name="AgentRelayHost",console=True,upx=False)
gui = EXE(pyz,common+[a.scripts[-1]],[],exclude_binaries=True,name="AgentRelay",console=False,upx=False)
bundle = COLLECT(host,gui,a.binaries,a.datas,name="AgentRelay",upx=False)
