import streamlit as st
import psutil
import pandas as pd
import plotly.graph_objects as go
from datetime import datetime
from collections import deque
import platform
import time
import subprocess
import os
import io
import zipfile
import shutil
import json
import socket
from collections import Counter

st.set_page_config(page_title="⚡ Task Manager Pro", page_icon="⚡", layout="wide")


def safe_rerun():
    """Compat wrapper to trigger a Streamlit rerun across versions.
    Prefer st.experimental_rerun() if available; otherwise toggle a session-state sentinel to force a rerun and stop execution.
    """
    try:
        # some Streamlit versions expose experimental_rerun
        getattr(st, 'experimental_rerun')()
        return
    except Exception:
        pass
    # fallback: toggling session state triggers a rerun
    key = '__rerun_sentinel'
    st.session_state[key] = not st.session_state.get(key, False)
    # stop this run so Streamlit restarts
    st.stop()

# --- Styling ---
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@400;900&display=swap');
.main-header {font-family:'Orbitron';font-size:2.5rem;text-align:center;color:#00f2fe;padding:20px;}
.glow-text {color:#00f2fe;}
</style>
""", unsafe_allow_html=True)

# --- App State ---
if 'cpu_history' not in st.session_state:
    st.session_state.cpu_history = deque(maxlen=60)
    st.session_state.memory_history = deque(maxlen=60)
    st.session_state.network_download_history = deque(maxlen=60)
    st.session_state.network_upload_history = deque(maxlen=60)
    st.session_state.time_history = deque(maxlen=60)
    st.session_state.last_net_io = psutil.net_io_counters()

def get_stats():
    cpu = psutil.cpu_percent(interval=0.1)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage('/')
    net = psutil.net_io_counters()
    cpu_per_core = psutil.cpu_percent(interval=0.1, percpu=True)
    return dict(
        cpu=cpu, cpu_per_core=cpu_per_core, mem=mem, disk=disk, net=net
    )

def get_procs():
    return pd.DataFrame([{
        'PID': p.info['pid'],
        'Name': p.info['name'],
        'CPU %': p.info['cpu_percent'],
        'Memory %': p.info['memory_percent']
    } for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent'])])

def net_speed():
    now = psutil.net_io_counters()
    old = st.session_state.last_net_io
    down = (now.bytes_recv - old.bytes_recv)//1024
    up = (now.bytes_sent - old.bytes_sent)//1024
    st.session_state.last_net_io = now
    return max(down, 0), max(up, 0)


def is_elevated():
    """Return True if the current process has elevated/root/admin privileges."""
    try:
        if os.name == 'nt':
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        else:
            return os.geteuid() == 0
    except Exception:
        return False


def build_recommendations(stats, prev_stats=None):
    """Return a list of recommended maintenance actions (label, cmd, desc) based on current stats and optional previous stats (diffs)."""
    recs = []
    try:
        mem_pct = getattr(stats.get('mem'), 'percent', None)
    except Exception:
        mem_pct = None
    try:
        disk = stats.get('disk')
    except Exception:
        disk = None

    prev_mem = None
    prev_free_pct = None
    if prev_stats:
        try:
            prev_mem = getattr(prev_stats.get('mem'), 'percent', None)
        except Exception:
            prev_mem = None
        try:
            pdisk = prev_stats.get('disk')
            if pdisk:
                prev_free_pct = (pdisk.free / pdisk.total) * 100
        except Exception:
            prev_free_pct = None

    # Memory recommendations
    try:
        if mem_pct is not None:
            mem_delta = (mem_pct - prev_mem) if prev_mem is not None else 0
            if mem_pct >= 85 or mem_delta > 10:
                if platform.system() == 'Darwin':
                    recs.append({'label': 'Free inactive memory (purge)', 'cmd': 'sudo purge', 'desc': 'Attempt to free disk-backed cache memory (may require developer tools).'})
                elif platform.system() == 'Windows':
                    recs.append({'label': 'Restart heavy apps', 'cmd': 'taskkill /PID <pid> /F', 'desc': 'Restart heavy applications (replace <pid> with actual PID).'})
                else:
                    recs.append({'label': 'Drop caches (Linux)', 'cmd': 'sudo sync; echo 3 | sudo tee /proc/sys/vm/drop_caches', 'desc': 'Free pagecache, dentries and inodes (requires sudo).'})
    except Exception:
        pass

    # Disk recommendations
    try:
        if disk:
            free_pct = (disk.free / disk.total) * 100 if disk.total else None
            free_delta = (free_pct - prev_free_pct) if (free_pct is not None and prev_free_pct is not None) else 0
            if free_pct is not None and (free_pct <= 15 or free_delta < -5):
                if platform.system() == 'Darwin':
                    recs.append({'label': 'Clear user cache', 'cmd': 'rm -rf ~/Library/Caches/*', 'desc': 'Clears user cache to free space.'})
                elif platform.system() == 'Windows':
                    recs.append({'label': 'Clean Temp Files', 'cmd': 'del /s /q %temp%\\* && for /d %i in (%temp%\\*) do rd /s /q "%i"', 'desc': 'Remove temp files from current user.'})
                else:
                    recs.append({'label': 'Autoremove & clean journal (Linux)', 'cmd': 'sudo apt autoremove -y && sudo journalctl --vacuum-size=100M', 'desc': 'Remove unused packages and shrink systemd journal (Debian/Ubuntu).'})
    except Exception:
        pass

    # CPU recommendations
    try:
        cpu = stats.get('cpu')
        prev_cpu = prev_stats.get('cpu') if prev_stats else None
        if cpu is not None:
            cpu_delta = (cpu - prev_cpu) if prev_cpu is not None else 0
            if cpu >= 90 or cpu_delta > 20:
                recs.append({'label': 'Restart heavy services', 'cmd': 'sudo systemctl restart <service>', 'desc': 'Restart misbehaving services (replace <service> with target).'})
                recs.append({'label': 'Reboot system', 'cmd': 'sudo reboot', 'desc': 'Reboot the machine to clear transient resource issues.'})
    except Exception:
        pass

    # network spike detection
    try:
        if prev_stats and 'net' in stats and 'net' in prev_stats:
            now_net = stats['net']
            prev_net = prev_stats['net']
            if hasattr(now_net, 'bytes_sent') and hasattr(prev_net, 'bytes_sent'):
                sent_delta = now_net.bytes_sent - prev_net.bytes_sent
                if sent_delta > (50 * 1024 * 1024):  # >50MB delta
                    recs.append({'label': 'Check large transfers', 'cmd': '', 'desc': 'Large network transfers detected — consider pausing backups or large uploads.'})
    except Exception:
        pass

    # de-duplicate
    seen = set(); out = []
    for r in recs:
        if r['label'] not in seen:
            out.append(r); seen.add(r['label'])
    return out

# --- Main UI ---
st.markdown('<div class="main-header">⚡ TASK MANAGER PRO ⚡</div>', unsafe_allow_html=True)
menu = st.sidebar.radio("Navigate", ["Dashboard", "Processes", "Network"])
auto_refresh = st.sidebar.checkbox("Auto Refresh (2s)", value=True)
if st.sidebar.button("Export System Snapshot (JSON)"):
    # gather a compact snapshot of key system state and offer as download
    try:
        snap = {}
        snap['timestamp'] = datetime.utcnow().isoformat() + 'Z'
        snap['platform'] = platform.platform()
        snap['stats'] = get_stats()
        try:
            snap['processes'] = get_procs().to_dict(orient='records')
        except Exception:
            snap['processes'] = []
        try:
            snap['net_if'] = {k: v._asdict() for k, v in psutil.net_if_stats().items()}
        except Exception:
            snap['net_if'] = {}
        try:
            snap['net_io'] = psutil.net_io_counters()._asdict()
        except Exception:
            snap['net_io'] = {}
        try:
            usage = shutil.disk_usage('/')
            snap['disk_usage'] = {'total': usage.total, 'used': usage.used, 'free': usage.free}
        except Exception:
            try:
                d = psutil.disk_usage('/')
                snap['disk_usage'] = {'total': d.total, 'used': d.used, 'free': d.free}
            except Exception:
                snap['disk_usage'] = {}

        data = json.dumps(snap, indent=2).encode('utf-8')
        st.download_button("Download system snapshot (JSON)", data=data, file_name='system_snapshot.json', mime='application/json')
    except Exception as e:
        st.error(f"Could not create snapshot: {e}")

if menu == "Dashboard":
    stats = get_stats()
    down, up = net_speed()
    now = datetime.now().strftime('%H:%M:%S')
    st.session_state.cpu_history.append(stats['cpu'])
    st.session_state.memory_history.append(stats['mem'].percent)
    st.session_state.network_download_history.append(down)
    st.session_state.network_upload_history.append(up)
    st.session_state.time_history.append(now)

    c1, c2, c3 = st.columns(3)
    c1.metric("CPU", f"{stats['cpu']:.1f}%")
    c2.metric("Memory", f"{stats['mem'].percent:.1f}%")
    c3.metric("Disk", f"{stats['disk'].percent:.1f}%")

    # Disk details and top usage (improved UI)
    st.markdown("---")
    st.subheader("Disk Usage Details")
    # Let user choose which mountpoint to inspect (handles multi-volume systems and APFS)
    try:
        parts = psutil.disk_partitions(all=False)
        mounts = [p.mountpoint for p in parts if p.mountpoint]
    except Exception:
        mounts = ['/'] if platform.system() != 'Windows' else [os.getenv('SystemDrive', 'C:') + '\\']

    default_mount = '/' if platform.system() != 'Windows' else os.getenv('SystemDrive', 'C:') + '\\'
    if default_mount not in mounts:
        mounts.insert(0, default_mount)

    selected_mount = st.selectbox('Select volume/mount to inspect', mounts, index=0)

    # compute usage using shutil for the selected mount (most reliable cross-platform)
    try:
        usage = shutil.disk_usage(selected_mount)
        total = usage.total
        free = usage.free
        used = usage.total - usage.free
    except Exception:
        try:
            d = psutil.disk_usage(selected_mount)
            total = d.total; used = d.used; free = d.free
        except Exception:
            # fallback to overall stats
            d = stats.get('disk')
            total = getattr(d, 'total', 0)
            used = getattr(d, 'used', 0)
            free = getattr(d, 'free', 0)

    col_total, col_used, col_free = st.columns(3)
    total_gb = total / (1024**3) if total else 0
    used_gb = used / (1024**3) if total else 0
    free_gb = free / (1024**3) if total else 0
    percent = (used / total) * 100 if total else 0
    col_total.metric("Total", f"{total_gb:.2f} GB")
    col_used.metric("Used", f"{used_gb:.2f} GB", delta=f"{percent:.1f}%")
    col_free.metric("Free", f"{free_gb:.2f} GB")

    # show a table of all mounts so user can compare quickly
    try:
        rows = []
        for p in parts:
            try:
                u = shutil.disk_usage(p.mountpoint)
                rows.append({'Mount': p.mountpoint, 'FS': p.fstype, 'Total_GB': round(u.total/1024**3,2), 'Used_GB': round((u.total - u.free)/1024**3,2), 'Free_GB': round(u.free/1024**3,2), 'Percent': round(((u.total - u.free)/u.total)*100,1)})
            except Exception:
                try:
                    d = psutil.disk_usage(p.mountpoint)
                    rows.append({'Mount': p.mountpoint, 'FS': p.fstype, 'Total_GB': round(d.total/1024**3,2), 'Used_GB': round(d.used/1024**3,2), 'Free_GB': round(d.free/1024**3,2), 'Percent': round(d.percent,1)})
                except Exception:
                    pass
        if rows:
            st.markdown('**All mounted volumes**')
            st.dataframe(pd.DataFrame(rows).sort_values('Percent', ascending=False), use_container_width=True)
    except Exception:
        pass

    with st.expander("Scan disk for top consumers (click to expand)"):
        st.markdown("Choose a path to scan and press Start Scan. Scanning large paths can take time.")
        default_base = '/' if platform.system() != 'Windows' else os.getenv('SystemDrive', 'C:') + '\\'
        scan_path = st.text_input("Scan path", value=default_base)
        min_size_mb = st.number_input("Minimum file size to consider (MB)", min_value=0, value=1)
        start = st.button("Start Scan")

        result_area = st.empty()
        if start:
            # perform scan and update UI in-place
            with result_area.container():
                st.info(f"Scanning {scan_path} ... this may take several minutes for large disks")
                spinner = st.spinner("Scanning filesystem...")
                try:
                    import heapq

                    top_n = 10
                    min_bytes = int(min_size_mb * 1024 * 1024)
                    file_heap = []  # min-heap of (size, path)
                    dir_sizes = {}

                    # walk the filesystem under scan_path
                    for root, dirs, files in os.walk(scan_path, topdown=True):
                        # skip system virtual filesystems
                        if any(p in root for p in ('/proc', '/dev', '/sys', '/run')):
                            continue
                        for name in files:
                            try:
                                fp = os.path.join(root, name)
                                sz = os.path.getsize(fp)
                            except Exception:
                                continue
                            if sz < min_bytes:
                                continue
                            if len(file_heap) < top_n:
                                heapq.heappush(file_heap, (sz, fp))
                            else:
                                if sz > file_heap[0][0]:
                                    heapq.heapreplace(file_heap, (sz, fp))

                        # aggregate size into top-level child bucket relative to scan_path
                        try:
                            rel = os.path.relpath(root, scan_path)
                            parts = rel.split(os.sep)
                            top_bucket = parts[0] if parts and parts[0] != '.' else os.path.basename(scan_path.rstrip(os.sep))
                            # sum files in this root
                            total_here = 0
                            for name in files:
                                try:
                                    total_here += os.path.getsize(os.path.join(root, name))
                                except Exception:
                                    pass
                            dir_sizes[top_bucket] = dir_sizes.get(top_bucket, 0) + total_here
                        except Exception:
                            pass

                    top_files = sorted(file_heap, reverse=True)
                    top_dirs = sorted(dir_sizes.items(), key=lambda x: x[1], reverse=True)[:top_n]

                    # display results in tables
                    if top_files:
                        df_files = pd.DataFrame([{
                            'Size_MB': f[0]/1024/1024,
                            'Path': f[1]
                        } for f in top_files])
                        st.subheader("Top files")
                        st.dataframe(df_files, use_container_width=True)
                        # CSV download
                        csv_files = df_files.to_csv(index=False).encode('utf-8')
                        st.download_button("Download files CSV", data=csv_files, file_name='top_files.csv', mime='text/csv')
                    else:
                        st.info("No files found matching the size criteria.")

                    if top_dirs:
                        df_dirs = pd.DataFrame([{
                            'Size_MB': s/1024/1024,
                            'TopPath': os.path.join(scan_path, d)
                        } for d, s in top_dirs])
                        st.subheader("Top folders (approx)")
                        st.dataframe(df_dirs, use_container_width=True)
                        csv_dirs = df_dirs.to_csv(index=False).encode('utf-8')
                        st.download_button("Download folders CSV", data=csv_dirs, file_name='top_folders.csv', mime='text/csv')
                    else:
                        st.info("No folder usage data available.")

                    # provide a ZIP containing both CSVs if available
                    try:
                        zip_buf = io.BytesIO()
                        with zipfile.ZipFile(zip_buf, 'w', zipfile.ZIP_DEFLATED) as zf:
                            if top_files:
                                zf.writestr('top_files.csv', csv_files)
                            if top_dirs:
                                zf.writestr('top_folders.csv', csv_dirs)
                        zip_buf.seek(0)
                        st.download_button("Download ZIP (all results)", data=zip_buf.getvalue(), file_name='disk_scan_results.zip', mime='application/zip')
                    except Exception:
                        pass

                except Exception as e:
                    st.error(f"Scan failed: {e}")
                finally:
                    spinner.__exit__(None, None, None)

    # Live graphs
    st.plotly_chart(go.Figure(
        data=[go.Scatter(x=list(st.session_state.time_history), y=list(st.session_state.cpu_history), line=dict(color="#00f2fe"))],
        layout=go.Layout(title="CPU % (Live)", yaxis=dict(range=[0,100]), template="plotly_dark")
    ), use_container_width=True)
    st.plotly_chart(go.Figure(
        data=[go.Scatter(x=list(st.session_state.time_history), y=list(st.session_state.memory_history), line=dict(color="#fe0fc2"))],
        layout=go.Layout(title="Memory % (Live)", yaxis=dict(range=[0,100]), template="plotly_dark")
    ), use_container_width=True)
    st.plotly_chart(go.Figure(
        data=[
            go.Scatter(x=list(st.session_state.time_history), y=list(st.session_state.network_download_history), line=dict(color="#00ff88"), name="Download"),
            go.Scatter(x=list(st.session_state.time_history), y=list(st.session_state.network_upload_history), line=dict(color="#ff6b6b"), name="Upload")
        ],
        layout=go.Layout(title="Network KB/s (Live)", template="plotly_dark")
    ), use_container_width=True)

    if auto_refresh:
        time.sleep(2)
        st.rerun()

elif menu == "Processes":
    st.subheader("Top Processes")
    ptab = get_procs().sort_values("CPU %", ascending=False).head(50)
    st.dataframe(ptab, use_container_width=True)
    # Dynamic recommendations based on current stats and previous snapshot
    try:
        prev_snap = st.session_state.get('last_snapshot_stats')
    except Exception:
        prev_snap = None
    try:
        current_stats = get_stats()
        recs = build_recommendations(current_stats, prev_snap)
        # store current as last snapshot for next diff
        st.session_state['last_snapshot_stats'] = current_stats
    except Exception:
        recs = []

    if recs:
        st.markdown("---")
        st.markdown("### Recommended Actions (based on recent performance)")
        for r in recs:
            cols = st.columns([3, 1])
            with cols[0]:
                st.write(f"**{r['label']}** — {r.get('desc','')}")
                if r.get('cmd'):
                    st.code(r['cmd'])
            with cols[1]:
                key = f"rec_{r['label']}"
                if st.button("Run / Prepare", key=key):
                    # OS-specific execution: on Windows run cmd, on others create script or run directly
                    try:
                        if platform.system() == 'Windows' and r.get('cmd'):
                            subprocess.Popen(["cmd.exe", "/c", r['cmd']])
                            st.success(f"Launched: {r['label']}")
                        elif r.get('cmd'):
                            # create a small script file and offer download (don't auto-run destructive commands)
                            fname = os.path.join(os.getcwd(), f"recommended_{r['label'].replace(' ','_')}.sh")
                            try:
                                with open(fname, 'w') as f:
                                    f.write('#!/bin/bash\n')
                                    f.write(r['cmd'] + '\n')
                                os.chmod(fname, 0o755)
                                st.info(f"Prepared script: {fname}")
                                st.download_button("Download script", data=open(fname,'rb'), file_name=os.path.basename(fname))
                            except Exception as e:
                                st.error(f"Could not prepare script: {e}")
                        else:
                            st.info('No safe command available; follow the description.')
                    except Exception as e:
                        st.error(f"Failed to run/prepare: {e}")
    pid = st.number_input("PID to kill", min_value=0, step=1)
    if st.button("Kill Process"):
        try:
            psutil.Process(int(pid)).terminate()
            st.success(f"Killed PID {int(pid)}")
            time.sleep(1)
            st.rerun()
        except Exception as e:
            st.error(str(e))

    # --- Process Details / Drill-down ---
    st.markdown("---")
    st.markdown("### Process Details (drill-down)")
    detail_pid = st.number_input("PID to inspect", min_value=0, step=1, key='detail_pid')
    if st.button("Show Details", key='show_details'):
        if detail_pid <= 0:
            st.info("Enter a valid PID to inspect.")
        else:
            try:
                p = psutil.Process(int(detail_pid))
                with st.expander(f"Details for PID {detail_pid}"):
                    # show elevated status
                    elevated_now = is_elevated()
                    if elevated_now:
                        st.success("App running with elevated privileges — detailed inspection available")
                    else:
                        st.info("App NOT elevated — some details (threads/connections) may be limited")

                    st.write("**Name:**", p.name())
                    st.write("**Executable:**", p.exe() if p.exe() else '')
                    st.write("**Cmdline:**", ' '.join(p.cmdline()) if p.cmdline() else '')
                    st.write("**Status:**", p.status())
                    st.write("**User:**", p.username())
                    # open files
                    try:
                        of = p.open_files()
                        if of:
                            st.subheader("Open files")
                            st.dataframe(pd.DataFrame([{'path': f.path, 'fd': f.fd} for f in of]), use_container_width=True)
                        else:
                            st.info("No open files listed for this process.")
                    except Exception:
                        st.info("Could not retrieve open files (permission or platform restriction).")

                    # threads
                    try:
                        th = p.threads()
                        if th:
                            st.subheader("Threads")
                            # threads() returns a list of thread objects; convert to dicts when possible
                            try:
                                th_rows = [t._asdict() if hasattr(t, '_asdict') else {'id': getattr(t, 'id', None), 'user_time': getattr(t, 'user_time', None), 'system_time': getattr(t, 'system_time', None)} for t in th]
                                st.dataframe(pd.DataFrame(th_rows), use_container_width=True)
                            except Exception:
                                st.dataframe(pd.DataFrame(th), use_container_width=True)
                        else:
                            st.info("No thread information available for this process.")
                    except Exception:
                        # fallback: at least show thread count if available
                        try:
                            cnt = p.num_threads()
                            st.info(f"Could not retrieve detailed threads. Thread count: {cnt} (permissions may restrict full details).")
                        except Exception:
                            st.info("Could not retrieve threads (permission or platform restriction).")

                    # connections for this process
                    try:
                        conns = p.connections(kind='inet')
                        if conns:
                            st.subheader("Connections")
                            conn_rows = []
                            for c in conns:
                                laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else ''
                                raddr = f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else ''
                                conn_rows.append({'Local': laddr, 'Remote': raddr, 'Status': c.status})
                            st.dataframe(pd.DataFrame(conn_rows), use_container_width=True)
                        else:
                            st.info("No inet connections for this process.")
                    except psutil.AccessDenied:
                        st.warning("Permission denied when retrieving process connections.")
                    except Exception:
                        st.info("Could not retrieve process connections.")

                    # --- lsof-based inspector ---
                    st.markdown("---")
                    st.markdown("**Inspect sockets (lsof)**")
                    if elevated_now:
                        if st.button("Run lsof for this PID", key=f'lsof_run_{detail_pid}'):
                            try:
                                res = subprocess.run(['lsof', '-nP', '-p', str(detail_pid)], capture_output=True, text=True, check=False)
                                out = res.stdout if res.stdout else res.stderr
                                st.subheader('lsof output')
                                st.code(out)
                                # attempt to parse TCP/UDP lines into a table
                                rows = []
                                for line in out.splitlines():
                                    line = line.strip()
                                    if not line or line.startswith('COMMAND'):
                                        continue
                                    parts = line.split()
                                    # assume NAME is last field, join leftovers
                                    if len(parts) >= 9:
                                        cmd = parts[0]; pidf = parts[1]; user = parts[2]; fd = parts[3]; typ = parts[4]; dev = parts[5]; size_off = parts[6]; node = parts[7]; name = ' '.join(parts[8:])
                                    else:
                                        # fallback: show raw line
                                        cmd = parts[0] if parts else ''
                                        pidf = parts[1] if len(parts) > 1 else ''
                                        user = parts[2] if len(parts) > 2 else ''
                                        fd = parts[3] if len(parts) > 3 else ''
                                        typ = parts[4] if len(parts) > 4 else ''
                                        dev = ''
                                        size_off = ''
                                        node = ''
                                        name = ' '.join(parts[5:]) if len(parts) > 5 else ''
                                    rows.append({'COMMAND': cmd, 'PID': pidf, 'USER': user, 'FD': fd, 'TYPE': typ, 'NODE': node, 'NAME': name})
                                if rows:
                                    st.subheader('Parsed lsof (network entries)')
                                    st.dataframe(pd.DataFrame(rows), use_container_width=True)
                            except FileNotFoundError:
                                st.error('lsof not found on the system.')
                            except Exception as e:
                                st.error(f'Failed to run lsof: {e}')
                    else:
                        st.info('To inspect sockets with lsof you can run this locally (in Terminal):')
                        st.code(f"sudo lsof -nP -p {detail_pid}")
                        lsof_text = st.text_area('Or paste lsof output here to parse', height=200, key=f'lsof_paste_{detail_pid}')
                        if lsof_text and st.button('Parse pasted lsof', key=f'parse_lsof_{detail_pid}'):
                            rows = []
                            for line in lsof_text.splitlines():
                                line = line.strip()
                                if not line or line.startswith('COMMAND'):
                                    continue
                                parts = line.split()
                                if len(parts) >= 9:
                                    cmd = parts[0]; pidf = parts[1]; user = parts[2]; fd = parts[3]; typ = parts[4]; dev = parts[5]; size_off = parts[6]; node = parts[7]; name = ' '.join(parts[8:])
                                else:
                                    cmd = parts[0] if parts else ''
                                    pidf = parts[1] if len(parts) > 1 else ''
                                    user = parts[2] if len(parts) > 2 else ''
                                    fd = parts[3] if len(parts) > 3 else ''
                                    typ = parts[4] if len(parts) > 4 else ''
                                    node = ''
                                    name = ' '.join(parts[5:]) if len(parts) > 5 else ''
                                rows.append({'COMMAND': cmd, 'PID': pidf, 'USER': user, 'FD': fd, 'TYPE': typ, 'NODE': node, 'NAME': name})
                            if rows:
                                st.subheader('Parsed lsof (from paste)')
                                st.dataframe(pd.DataFrame(rows), use_container_width=True)
                    # provide a JSON snapshot for this process
                    try:
                        proc_snap = {
                            'pid': p.pid,
                            'name': p.name(),
                            'exe': p.exe() if p.exe() else '',
                            'cmdline': p.cmdline(),
                            'status': p.status(),
                            'username': p.username()
                        }
                        data = json.dumps(proc_snap, indent=2).encode('utf-8')
                        st.download_button('Download process JSON', data=data, file_name=f'proc_{p.pid}.json', mime='application/json')
                    except Exception:
                        pass
            except psutil.NoSuchProcess:
                st.error(f"No such process: {detail_pid}")
            except Exception as e:
                st.error(f"Error inspecting PID {detail_pid}: {e}")

    # --- Windows Optimization Commands (only shown on Windows) ---
    if platform.system() == 'Windows':
        st.markdown("---")
        st.markdown("### Windows Optimization (one-click)")
        st.caption("These are common maintenance commands for Windows. Run them on Windows as Administrator.")

        win_cmds = [
            {"label": "System File Check (sfc)", "cmd": "sfc /scannow", "desc": "Verifies and repairs system files."},
            {"label": "DISM Restore Health", "cmd": "DISM /Online /Cleanup-Image /RestoreHealth", "desc": "Repairs Windows image (run as admin)."},
            {"label": "Check Disk (C:)", "cmd": "chkdsk C: /f", "desc": "Checks and fixes disk errors (may prompt to schedule on reboot)."},
            {"label": "Disable Hibernation", "cmd": "powercfg -h off", "desc": "Turns off hibernation to free disk space."},
            {"label": "Clean Temp Files", "cmd": "del /s /q %temp%\\* && for /d %i in (%temp%\\*) do rd /s /q \"%i\"", "desc": "Removes files from the current user's temp folder."}
        ]

        for item in win_cmds:
            cols = st.columns([3, 1])
            with cols[0]:
                st.write(f"**{item['label']}**  —  {item['desc']}")
                st.code(item['cmd'])
            with cols[1]:
                key = f"run_{item['label']}"
                if st.button("Run / Prepare", key=key):
                    try:
                        # Run command in a new cmd window
                        subprocess.Popen(["cmd.exe", "/c", item['cmd']])
                        st.success(f"Launched: {item['label']}")
                    except Exception as e:
                        st.error(f"Failed to run: {e}")
    
    # --- macOS Optimization Commands (only shown on macOS) ---
    if platform.system() == 'Darwin':
        st.markdown("---")
        st.markdown("### macOS Optimization (one-click)")
        st.caption("Common maintenance commands for macOS. On macOS they'll open a new Terminal window to run; some commands require sudo.")

        mac_cmds = [
            {"label": "Flush DNS & mDNSResponder", "cmd": "sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder", "desc": "Flushes DNS cache and restarts mDNSResponder."},
            {"label": "Run maintenance scripts", "cmd": "sudo periodic daily weekly monthly", "desc": "Runs macOS periodic maintenance scripts (cleans logs/tmp)."},
            {"label": "Rebuild Spotlight index", "cmd": "sudo mdutil -E /", "desc": "Forces Spotlight to reindex the main volume."},
            {"label": "Free inactive memory (purge)", "cmd": "sudo purge", "desc": "Attempts to free disk-backed memory (may require developer tools)."},
            {"label": "Clear user cache", "cmd": "rm -rf ~/Library/Caches/*", "desc": "Clears current user's caches (may free space)."}
        ]

        for item in mac_cmds:
            cols = st.columns([3, 1])
            with cols[0]:
                st.write(f"**{item['label']}**  —  {item['desc']}")
                st.code(item['cmd'])
            with cols[1]:
                key = f"mac_run_{item['label']}"
                if st.button("Run / Prepare", key=key):
                    # write a temporary shell script and open it in Terminal
                    fname = os.path.join(os.getcwd(), f"{item['label'].replace(' ', '_')}.sh")
                    try:
                        with open(fname, 'w') as f:
                            f.write('#!/bin/bash\n')
                            f.write(item['cmd'] + '\n')
                            f.write('read -p "Press enter to close..."\n')
                        os.chmod(fname, 0o755)
                        # Use AppleScript to open Terminal and run the script
                        applescript = f'tell application "Terminal" to do script "/bin/bash \"{fname}\""'
                        subprocess.Popen(["osascript", "-e", applescript])
                        st.success(f"Launched: {item['label']} in Terminal")
                    except Exception as e:
                        st.error(f"Failed to prepare/run: {e}")

elif menu == "Network":
    st.subheader("Network Stats")
    net = psutil.net_io_counters()
    st.metric("Sent (MB)", f"{net.bytes_sent/1024/1024:.2f}")
    st.metric("Recv (MB)", f"{net.bytes_recv/1024/1024:.2f}")

    st.markdown("---")
    st.subheader("Per-interface IO")
    if_addrs = psutil.net_if_addrs()
    if_stats = psutil.net_if_stats()
    io_counters = psutil.net_io_counters(pernic=True)

    rows = []
    for iface, addrs in if_addrs.items():
        mac = ''
        ips = []
        for a in addrs:
            if a.family.name == 'AF_LINK':
                mac = a.address
            else:
                ips.append(a.address)
        stats = if_stats.get(iface)
        io = io_counters.get(iface)
        rows.append({
            'Interface': iface,
            'MAC': mac,
            'IPs': ', '.join(ips),
            'Up': stats.isup if stats else False,
            'Speed(Mbps)': stats.speed if stats else None,
            'Sent KB': f"{(io.bytes_sent//1024) if io else 0}",
            'Recv KB': f"{(io.bytes_recv//1024) if io else 0}"
        })

    st.dataframe(pd.DataFrame(rows), use_container_width=True)

    st.markdown("---")
    st.subheader("Active Connections")
    st.markdown("Use the controls to filter and group active network connections. If items are empty, you may need to run the app with elevated privileges to see per-process details.")

    # controls: filter, resolve hostnames, refresh, grouping
    cols_ctrl = st.columns([2, 1, 1, 1])
    with cols_ctrl[0]:
        status_filter = st.selectbox('Status filter', options=['ALL', 'ESTABLISHED', 'LISTEN', 'CLOSE_WAIT', 'TIME_WAIT', 'NONE'], index=0)
    with cols_ctrl[1]:
        resolve_names = st.checkbox('Resolve remote hostnames', value=False)
    with cols_ctrl[2]:
        group_by_proc = st.checkbox('Group by process (PID)', value=True)
    with cols_ctrl[3]:
        if st.button('Refresh'):
            safe_rerun()

    elevated = is_elevated()
    try:
        conns = psutil.net_connections(kind='inet')
    except psutil.AccessDenied:
        st.warning("Permission denied: cannot list all network connections. Run Streamlit with elevated privileges to see per-process connections.")
        conns = []
    except Exception as e:
        st.error(f"Error fetching connections: {e}")
        conns = []

    # build a friendly list of connections
    conn_rows = []
    for c in conns:
        try:
            laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else ''
            raddr = f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else ''
            if status_filter != 'ALL' and c.status != status_filter:
                continue
            pid = c.pid
            proc_name = ''
            if pid and elevated:
                try:
                    proc_name = psutil.Process(pid).name()
                except Exception:
                    proc_name = ''

            remote_host = ''
            if resolve_names and c.raddr:
                try:
                    remote_host = socket.gethostbyaddr(c.raddr.ip)[0]
                except Exception:
                    remote_host = ''

            conn_rows.append({
                'Proto': str(c.type).split('.')[-1],
                'Local': laddr,
                'Remote': raddr,
                'Remote Host': remote_host,
                'State': c.status,
                'PID': pid,
                'Process': proc_name
            })
        except Exception:
            continue

    if not conn_rows:
        st.info("No active connections found or insufficient permissions to list connections.")
        st.stop()

    df_conns = pd.DataFrame(conn_rows)

    # Provide a compact summary grouped by process if requested
    if group_by_proc:
        # show top processes by number of connections
        summary = df_conns.groupby(['PID', 'Process']).size().reset_index(name='Connections')
        summary = summary.sort_values('Connections', ascending=False)
        st.markdown('**Top processes by connection count**')
        st.dataframe(summary, use_container_width=True)

        # allow user to pick a process to expand
        proc_options = summary.apply(lambda r: f"{r['Process']} (PID {int(r['PID']) if not pd.isna(r['PID']) else 'N/A'}) - {int(r['Connections'])} conns", axis=1).tolist()
        if proc_options:
            sel = st.selectbox('Select process to inspect connections', options=proc_options)
            if sel:
                # parse selected PID from label
                import re
                m = re.search(r'PID (\d+)', sel)
                if m:
                    sel_pid = int(m.group(1))
                    sel_rows = df_conns[df_conns['PID'] == sel_pid]
                    st.markdown(f"**Connections for PID {sel_pid}**")
                    st.dataframe(sel_rows.sort_values('State'), use_container_width=True)
    else:
        # flat table view
        st.markdown('**Connections (flat view)**')
        st.dataframe(df_conns.sort_values(['State', 'Process']), use_container_width=True)

    # always offer CSV export
    try:
        csv_buf = df_conns.to_csv(index=False).encode('utf-8')
        st.download_button('Download connections CSV', data=csv_buf, file_name='connections.csv', mime='text/csv')
    except Exception:
        pass

# --- End ---