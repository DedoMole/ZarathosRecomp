"""List IOP module (IRX) import tables: library name/version and imported ordinals (stub 'jr ra; addiu zero,zero,N')."""
import struct, sys
NAMES = {
 'thbase': {4:'CreateThread',5:'DeleteThread',6:'StartThread',7:'StartThreadArgs',8:'ExitThread',9:'ExitDeleteThread',10:'TerminateThread',11:'iTerminateThread',14:'ChangeThreadPriority',15:'iChangeThreadPriority',16:'RotateThreadReadyQueue',18:'ReleaseWaitThread',19:'iReleaseWaitThread',20:'GetThreadId',22:'ReferThreadStatus',24:'SleepThread',25:'WakeupThread',26:'iWakeupThread',27:'CancelWakeupThread',29:'SuspendThread',31:'ResumeThread',33:'DelayThread',34:'GetSystemTime',35:'SetAlarm',36:'iSetAlarm',37:'CancelAlarm',38:'iCancelAlarm',39:'USec2SysClock',40:'SysClock2USec',41:'GetSystemStatusFlag'},
 'thsemap': {4:'CreateSema',5:'DeleteSema',6:'SignalSema',7:'iSignalSema',8:'WaitSema',9:'PollSema',11:'ReferSemaStatus'},
 'thevent': {4:'CreateEventFlag',5:'DeleteEventFlag',6:'SetEventFlag',7:'iSetEventFlag',8:'ClearEventFlag',9:'iClearEventFlag',10:'WaitEventFlag',11:'PollEventFlag',13:'ReferEventFlagStatus'},
 'intrman': {4:'RegisterIntrHandler',5:'ReleaseIntrHandler',6:'EnableIntr',7:'DisableIntr',8:'CpuDisableIntr',9:'CpuEnableIntr',17:'CpuSuspendIntr',18:'CpuResumeIntr',23:'QueryIntrContext'},
 'timrman': {4:'AllocHardTimer',5:'ReferHardTimer',6:'FreeHardTimer',7:'SetTimerMode',8:'GetTimerStatus',9:'SetTimerCounter',10:'GetTimerCounter',11:'SetTimerCompare',12:'GetTimerCompare',13:'SetHoldMode',14:'GetHoldMode',15:'GetHoldReg',16:'GetHardTimerIntrCode',20:'SetTimerHandler',23:'SetOverflowHandler'},
 'vblank': {4:'WaitVblankStart',5:'WaitVblankEnd',6:'WaitVblank',7:'WaitNonVblank',8:'RegisterVblankHandler',9:'ReleaseVblankHandler'},
 'sifcmd': {4:'InitCmd',8:'SetCmdBuffer',10:'AddCmdHandler',11:'RemoveCmdHandler',12:'SendCmd',13:'iSendCmd',14:'InitRpc',15:'BindRpc',16:'CallRpc',17:'RegisterRpc',19:'SetRpcQueue',22:'RpcLoop'},
 'sifman': {5:'sceSifInit',7:'sceSifSetDma',8:'sceSifDmaStat',29:'sceSifCheckInit'},
 'libsd': {}, 'cdvdman': {4:'sceCdInit',6:'sceCdRead',8:'sceCdSeek',11:'sceCdSync',12:'sceCdGetDiskType',13:'sceCdGetError',14:'sceCdTrayReq',19:'sceCdDiskReady',20:'sceCdStop',24:'sceCdSearchFile',28:'sceCdStatus'},
 'dmacman': {}, 'loadcore': {}, 'sysmem': {4:'AllocSysMemory',5:'FreeSysMemory',6:'QueryMemSize',7:'QueryMaxFreeMemSize',8:'QueryTotalFreeMemSize',14:'Kprintf'},
}
d = open(sys.argv[1], 'rb').read()
i = 0
while True:
    i = d.find(b'\x00\x00\xe0\x41', i)
    if i < 0: break
    if i % 4: i += 1; continue
    ver = struct.unpack_from('<H', d, i + 8)[0]
    name = d[i + 12:i + 20].split(b'\0')[0].decode('latin1', 'replace')
    j = i + 20; ords = []
    while j + 8 <= len(d):
        a, b = struct.unpack_from('<II', d, j)
        if a != 0x03e00008: break
        ords.append(b & 0xffff); j += 8
    lib = NAMES.get(name, {})
    print(f"{name:10} v{ver>>8}.{ver&0xff}: " + ', '.join(f"{o}" + (f"={lib[o]}" if o in lib else '') for o in ords))
    i = j
