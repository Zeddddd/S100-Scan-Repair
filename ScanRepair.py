"""SHARE interrupted recording recovery. Python 3.12+, standard library."""
from pathlib import Path
import os, sys, struct, shutil, json, collections, time, io

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def u(n): return struct.pack('<I', n)
def q(n): return struct.pack('<Q', n)
def field(x): return u(len(x))+x
def header(**kw):
    return field(b''.join(field(k.encode()+b'='+v) for k,v in sorted(kw.items())))

def exact(f,n):
    x=f.read(n)
    if len(x)!=n: raise EOFError('记录末尾不完整')
    return x

def number(f): return struct.unpack('<I',exact(f,4))[0]

def record(f):
    n=number(f)
    check(0<n<=65536,'记录头异常，已停止')
    h=io.BytesIO(exact(f,n))
    r={}
    while h.tell()<n:
        m=number(h)
        check(m<=n,'字段长度异常')
        k,v=exact(h,m).split(b'=',1)
        r[k.decode()]=v
    return r,number(f)

def baghead(f):
    check(exact(f,13)==b'#ROSBAG V2.0\n','仅支持 ROS BAG 2.0')
    h,n=record(f)
    check(h['op']==b'\3' and f.tell()+n==4117,'不支持的文件头')
    exact(f,n)
    return struct.unpack('<Q',h['index_pos'])[0]

def rebuild(src,dest,progress):
    size=src.stat().st_size
    con={}; topics={}; chunks=[]; counts=collections.Counter()
    low=float('inf'); high=0; cut=0
    with src.open('rb',buffering=2**20) as f,dest.open('xb') as g:
        check(not baghead(f),'数据包已有索引，不重复处理')
        f.seek(0); g.write(exact(f,4117))
        while f.tell()<size:
            start=f.tell()
            try: h,n=record(f)
            except EOFError:
                cut=size-start; break
            if h['op']==b'\4':
                if f.tell()+n>size:
                    cut=size-start; break
                f.seek(n,1); continue
            check(h['op']==b'\5' and h['compression']==b'none','仅支持未压缩的 ROS BAG 数据块')
            base=f.tell()
            check(n<=512*2**20 and (n or size-base<=512*2**20),'单块超过 512 MB，停止处理')
            raw=f.read(n or size-base)
            data=io.BytesIO(raw)
            idx=collections.defaultdict(list)
            times=[]
            while data.tell()<len(raw):
                off=data.tell()
                try:
                    r,m=record(data)
                    if data.tell()+m>len(raw): raise EOFError()
                except EOFError:
                    check(f.tell()==size,'中间数据块损坏')
                    cut=size-base-off; raw=raw[:off]; break
                c=r['conn']
                check(len(c)==4,'连接号异常')
                data.seek(m,1)
                if r['op']==b'\7':
                    topics[c]=r['topic'].decode()
                    con[c]=raw[off:data.tell()]
                else:
                    check(r['op']==b'\2' and c in con,'消息类型或连接信息异常')
                    t=r['time']; stamp=struct.unpack('<II',t)
                    check(stamp[1]<10**9,'时间戳异常')
                    times.append(stamp)
                    idx[c].append((stamp,t+u(off)))
                    counts[topics[c]]+=1
            if not times:
                check(f.tell()==size,'空数据块')
                cut=size-start; break
            lo,hi=min(times),max(times)
            low=min(low,lo[0]+lo[1]/1e9); high=max(high,hi[0]+hi[1]/1e9)
            pos=g.tell()
            g.write(header(compression=b'none',op=b'\5',size=u(len(raw)))+u(len(raw)))
            g.write(raw)
            for c,v in sorted(idx.items()):
                g.write(header(conn=c,count=u(len(v)),op=b'\4',ver=u(1))+field(b''.join(x[1] for x in sorted(v))))
            chunks.append(header(chunk_pos=q(pos),count=u(len(idx)),end_time=struct.pack('<II',*hi),
                                 op=b'\6',start_time=struct.pack('<II',*lo),ver=u(1))+
                          field(b''.join(c+u(len(v)) for c,v in sorted(idx.items()))))
            progress(f.tell()/size)
            if cut: break
        check(chunks,'未发现可恢复的完整消息')
        ip=g.tell()
        for c in sorted(con): g.write(con[c])
        g.writelines(chunks)
        g.seek(13)
        g.write(header(chunk_count=u(len(chunks)),conn_count=u(len(con)),index_pos=q(ip),op=b'\3'))
    with dest.open('rb') as f:
        check(baghead(f)==ip,'回读文件头失败')
        f.seek(ip)
        for c in sorted(con): check(exact(f,len(con[c]))==con[c],'连接表校验失败')
        for x in chunks: check(exact(f,len(x))==x,'分块目录校验失败')
        check(not f.read(1),'文件结尾异常')
    return counts,low,high,cut,len(chunks)

def snapshot(src):
    result={}
    for f in src.rglob('*'):
        check(not (f.is_symlink() or f.is_junction()),'目录包含链接，无法安全复制')
        st=f.stat()
        result[f]=(st.st_size,st.st_mtime_ns)
    return result

def run(src,folder=None,log=print,progress=lambda n:None):
    src=Path(src).resolve()
    meta=src/'project_info.json'
    check(meta.is_file(),'请选择直接包含 project_info.json 的单次扫描目录')
    j=json.loads(meta.read_text(encoding='utf-8-sig'))
    check(isinstance(j,dict) and isinstance(j.get('project_finished'),bool),
          '未找到有效项目状态，请检查扫描目录')
    log('按文件格式检查，不限制设备型号。')
    files=snapshot(src)
    bags=[]
    for parent,key in [(src,'all_'),(src/'info','info_')]:
        matches=[f for f in files if f.parent==parent and f.name.startswith(key) and f.name.endswith(('.bag.active','.bag'))]
        check(len(matches)==1,'需要唯一的 '+key+' 数据包，请检查缺失或重名文件')
        f=matches[0]
        with f.open('rb') as stream:
            ip=baghead(stream)
            if not ip:
                first,_=record(stream)
                check(first.get('op')==b'\5' and first.get('compression')==b'none',
                      '首块缺失或不支持该压缩格式')
        log(('主数据包' if parent==src else '辅助包')+'   '+('已有索引' if ip else '缺少索引'))
        bags.append((f,ip))
    if all(ip for f,ip in bags):
        check(j.get('project_finished'),'已有索引但项目未完成，此类情况需单独检查')
        log('项目已完成，无需重建索引。'); return
    check(not j.get('project_finished') and all(not ip and f.suffix=='.active' for f,ip in bags),
          '项目状态与典型中断不符，未修改')
    total=sum(v[0] for v in files.values())
    need=int(total*1.1)+64*2**20
    log(f'初检通过，修复时还将验证雷达记录。建议预留 {need/2**30:.2f} GB。')
    if not any((src/'pointcloud.pcd').glob('*.pcd')): log('缺少 PCD 预览，本工具不生成点云。')
    if not folder: return
    folder=Path(folder).resolve()
    check(folder.is_dir() and not folder.is_relative_to(src),'输出位置须为原扫描目录以外的现有文件夹')
    check(shutil.disk_usage(folder).free>=need,'输出磁盘空间不足')
    job=folder/time.strftime('Scan_%Y%m%d_%H%M%S')
    job.mkdir()
    tmp=job/'partial'; tmp.mkdir()
    log('正在复制配套文件…')
    for f in files:
        dst=tmp/f.relative_to(src)
        if f.is_dir(): dst.mkdir(exist_ok=True,parents=True)
        elif f!=meta and f.suffix!='.active':
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(f,dst)
        elif f.suffix=='.active': check(f in [x[0] for x in bags],'存在其他未完成记录，已停止')
    done=0; lines=[]
    def note(s):
        lines.append(s); log(s)
    for f,_ in bags:
        label='主数据包' if f.parent==src else '辅助包'
        log('重建索引  '+label)
        cnt,start,end,cut,num=rebuild(f,(tmp/f.relative_to(src)).with_suffix(''),
                                      lambda v:progress((done+files[f][0]*v)/total))
        done+=files[f][0]
        note(f'{label}   {num} 块，{sum(cnt.values())} 条消息，尾部舍弃 {cut} 字节')
        if f.parent==src:
            radar=[k for k in ('/lidar_packets','/livox/lidar') if cnt[k]]
            check(len(radar)==1,'未识别雷达记录或存在多路雷达，未生成完成项目')
            frames=cnt[radar[0]]
            note('雷达记录类型为 '+('Livox' if radar[0]=='/livox/lidar' else 'Lidar packets'))
            sec=round(end-start,1)
            j.update(work_duration=sec,project_finished=True)
            for key,topic in [('left_image_count','/camera_agent/img_left/compressed'),
                              ('right_image_count','/camera_agent/img_right/compressed'),
                              ('navi_image_count','/usb_cam/image_raw/compressed')]:
                if cnt[topic]:
                    j[key]=cnt[topic]
                elif key in j:
                    note('有相机通道未识别，保留其原始计数。')
            left=cnt['/camera_agent/img_left/compressed'] or '未知'
            right=cnt['/camera_agent/img_right/compressed'] or '未知'
            note(f"估算记录时长 {sec} 秒，雷达 {frames} 条，左右照片 {left} / {right} 张")
            try:
                last=float((tmp/'frame_pose.txt').read_text().strip().splitlines()[-1].split()[0])
                note(f'记录末尾比最后轨迹晚 {max(0,end-last):.1f} 秒。')
            except (OSError,ValueError,IndexError): note('未能读取轨迹终点。')
    check(snapshot(src)==files,'运行期间原目录发生变化，请停止采集后重试')
    j['data_size']=sum(f.stat().st_size for f in tmp.rglob('*') if f.is_file() and f.name not in ('merge.las','PotreeConverter.tar'))
    j.setdefault('human-readable',{}).update(work_duration=f'{int(sec//3600)}h-{int(sec//60%60)}m-{int(sec%60)}s',data_size=f"{j['data_size']/2**30:.1f}G")
    (tmp/meta.name).write_text(json.dumps(j,indent=4),encoding='utf-8')
    note('已校验索引目录。副本已标记完成，未补厂商签名、日志、轨迹或点云，官方导入需另行验证。')
    (job/'修复报告.txt').write_text('\n'.join(lines),encoding='utf-8-sig')
    target=job/src.name
    tmp.rename(target); progress(1); log('请点击“打开结果目录”查看副本。')
    return target


def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog
    import queue,threading
    if sys.platform=='win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ScanRepair.Local.Desktop')
    root=tk.Tk()
    icon=Path(__file__).with_suffix('.ico')
    if icon.exists():
        root.iconbitmap(default=str(icon))
    root.title('扫描修复助手  |  1.1.1')
    root.geometry('800x590')
    root.minsize(690,550)
    root.configure(bg='#eff3f6')
    font=('Microsoft YaHei UI',10)
    root.option_add('*Font',font)
    bar=tk.Frame(root,bg='#123346',padx=25,pady=16)
    bar.pack(fill='x')
    tk.Label(bar,text='扫描修复助手',bg='#123346',fg='white',font=(font[0],17,'bold')).pack(side='left')
    tk.Label(bar,text='离线处理   /   只写副本',bg='#123346',fg='#89dfd2').pack(side='right')
    panel=tk.Frame(root,bg='#eff3f6',padx=24,pady=15)
    panel.pack(fill='both',expand=True)
    panel.columnconfigure(1,weight=1);panel.rowconfigure(6,weight=1)
    values=[tk.StringVar(),tk.StringVar()]
    controls=[]; events=queue.Queue(); busy=False; result=None
    def choose(i):
        selected=filedialog.askdirectory(title=['选择单次扫描目录','选择保存副本的位置'][i])
        if selected:
            values[i].set(str(Path(selected)))
            if not i and not values[1].get(): values[1].set(str(Path(selected).parent))
    def button(parent,title,command,color='#e0e8ee',fg='#123346'):
        return tk.Button(parent,text=title,command=command,bg=color,fg=fg,relief='flat',
                         padx=13,pady=5,cursor='hand2')
    for i,label in enumerate(['扫描目录','输出位置']):
        tk.Label(panel,text=label,bg='#eff3f6',fg='#163b4c').grid(row=i,column=0,pady=9)
        e=ttk.Entry(panel,textvariable=values[i],font=font)
        e.grid(row=i,column=1,sticky='ew',padx=12,ipady=4)
        b=button(panel,'浏览…',lambda i=i:choose(i))
        b.grid(row=i,column=2)
        controls.extend([e,b])
    tk.Label(panel,text='请选择含 project_info.json 的单次扫描目录。请先停止采集，等待文件复制完成。',bg='#eff3f6',fg='#456175').grid(row=2,columnspan=3,sticky='w',pady=6)
    actions=tk.Frame(panel,bg='#eff3f6');actions.grid(row=3,columnspan=3,sticky='ew',pady=10)
    status=tk.StringVar(value='等待选择目录')
    meter=ttk.Progressbar(panel,maximum=100)
    meter.grid(row=4,columnspan=3,sticky='ew')
    tk.Label(panel,textvariable=status,bg='#eff3f6',fg='#096e65').grid(row=5,columnspan=3,sticky='w',pady=6)
    box=tk.Text(panel,wrap='char',height=10,width=35,padx=14,pady=10,relief='flat',fg='#193a4d',state='disabled')
    box.grid(row=6,columnspan=3,sticky='nsew')
    def write(s):
        box.configure(state='normal');box.insert('end',s+'\n');box.see('end');box.configure(state='disabled')
    write('支持 SHARE S100 和 S20。仅处理两份 .bag.active 均未完成的项目。\n不会补造厂商签名、轨迹或点云。恢复后仍需在官方软件中验证。')
    def begin(repair):
        nonlocal busy,result
        if busy:return
        a,b=[v.get().strip().strip('"') for v in values]
        busy=True;result=None
        for w in controls+[opener]:w.configure(state='disabled')
        box.configure(state='normal');box.delete('1.0','end');box.configure(state='disabled')
        status.set('正在检查…');meter['value']=0
        def worker():
            try:
                check(a and (not repair or b),'请先选择目录')
                target=run(a,b if repair else None,lambda s:events.put(('log',s)),lambda v:events.put(('p',v)))
                events.put(('done',target))
            except Exception as exc: events.put(('error',str(exc) or type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def poll():
        nonlocal busy,result
        while not events.empty():
            kind,value=events.get()
            if kind=='log':write(value)
            elif kind=='p':
                meter['value']=value*100;status.set(f'修复中   {value:.0%}')
            else:
                busy=False
                for w in controls:w.configure(state='normal')
                if kind=='error':
                    status.set('未完成，请查看提示');write(value)
                elif value:
                    result=value;status.set('已生成副本和修复报告');opener.configure(state='normal')
                else:status.set('检查结束')
        root.after(100,poll)
    for i,title in enumerate(['检查项目','生成修复副本']):
        w=button(actions,title,lambda i=i:begin(i),*(['#00776c','white'] if i else []))
        w.pack(side='left',padx=(0,10));controls.append(w)
    opener=button(actions,'打开结果目录',lambda:os.startfile(result.parent))
    opener.pack(side='right');opener.configure(state='disabled')
    root.protocol('WM_DELETE_WINDOW',lambda:status.set('正在处理，请等待任务结束') if busy else root.destroy())
    poll()
    root.mainloop()

if __name__=='__main__':
    gui()

