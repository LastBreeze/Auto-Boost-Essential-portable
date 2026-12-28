import sys
import subprocess
import os
import shutil
import glob
import re
import urllib.parse
import urllib.request
from wakepy import keep

SVT_BUILD_ROOT = os.path.join("SVT-AV1-Essential builds", "SVT-AV1-Essential_v4.0.1-Essential")
STANDARD_SVT_BUILD = os.path.join(SVT_BUILD_ROOT, "Clang 22.1.1 x86-64-v3", "SvtAv1EncApp.exe")
AVX512_SVT_BUILD = os.path.join(SVT_BUILD_ROOT, "Clang 22.1.1 icelake-server + znver4", "SvtAv1EncApp.exe")

# SVT-AV1-Essential's --preset range (Source/API/EbSvtAv1Enc.h: -1 .. ENC_M13).
MIN_SVT_PRESET = -1
MAX_SVT_PRESET = 13

# Batch files set the effort for each pass in FAST_SPEED / FINAL_SPEED.  Only five presets
# have a --speed name (slower 2, slow 4, medium 5, fast 6, faster 8), so an unnamed preset
# is written as a bare number, e.g. FINAL_SPEED=1.  Auto-Boost-Essential.py accepts only the
# names, so a numeric speed is translated here into a --preset carried in that pass's params.
SPEED_TO_PARAMS = {"--fast-speed": "--fast-params", "--final-speed": "--final-params"}


def parse_numeric_speed(value):
    """Return the preset number if a *_SPEED value is numeric, or None if it is a name."""
    try:
        preset = int(value)
    except ValueError:
        return None
    if preset < MIN_SVT_PRESET or preset > MAX_SVT_PRESET:
        print(f"[Dispatch] ERROR: preset {preset} is outside the range "
              f"[{MIN_SVT_PRESET}-{MAX_SVT_PRESET}] supported by SVT-AV1-Essential.")
        sys.exit(1)
    return preset


def copy_svt_encoder(tools_dir, input_dir, use_avx512):
    """Copy the selected SVT-AV1-Essential executable into videos-input.

    Auto-Boost-Essential.py runs from videos-input, so SvtAv1EncApp.exe needs
    to be placed there.  --avx512 selects the optimized build; otherwise the
    packaged root tools/SvtAv1EncApp.exe is used, with an x86-64-v3 build
    fallback if the root exe is missing.
    """
    candidates = []
    if use_avx512:
        candidates.append(os.path.join(tools_dir, AVX512_SVT_BUILD))
    else:
        candidates.append(os.path.join(tools_dir, "SvtAv1EncApp.exe"))
        candidates.append(os.path.join(tools_dir, STANDARD_SVT_BUILD))

    selected = None
    for candidate in candidates:
        if os.path.exists(candidate):
            selected = candidate
            break

    if selected is None:
        requested = "AVX-512" if use_avx512 else "standard"
        print(f"[Dispatch] ERROR: Could not find the requested {requested} SvtAv1EncApp.exe.")
        for candidate in candidates:
            print(f"[Dispatch] Checked: {candidate}")
        sys.exit(1)

    dst = os.path.join(input_dir, "SvtAv1EncApp.exe")
    try:
        shutil.copy2(selected, dst)
        label = "AVX-512" if use_avx512 else "standard"
        print(f"[Dispatch] Using {label} SVT-AV1-Essential executable: {selected}")
    except Exception as e:
        print(f"[Dispatch] ERROR: Failed to copy SvtAv1EncApp.exe: {e}")
        sys.exit(1)

# --- ntfy notifications (set up with extras\ntfy-setup.bat) ---
# settings.txt in the package root may hold one or more ntfy= lines naming an
# ntfy.txt (secretword= / pcname=). Without one, tools\ntfy.txt is tried.
# A missing or broken config is never fatal: notifications are simply skipped.

def load_ntfy_locations(settings_path):
    locations = []
    try:
        with open(settings_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith(("#", ";", "[")) or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip().lower() == "ntfy":
                    locations.append(value.strip())
    except OSError:
        pass
    return locations or [""]


def resolve_ntfy_path(configured_path, root_dir, tools_dir):
    configured_path = (configured_path or "").strip().strip('"')
    if not configured_path:
        return os.path.join(tools_dir, "ntfy.txt")
    if re.match(r"^[A-Za-z]:[\\/]", configured_path) or os.path.isabs(configured_path):
        return configured_path
    return os.path.join(root_dir, configured_path)


def read_ntfy_config(root_dir, tools_dir):
    for location in load_ntfy_locations(os.path.join(root_dir, "settings.txt")):
        if location.lower() in ("false", "off", "none", "disabled"):
            continue
        ntfy_path = resolve_ntfy_path(location, root_dir, tools_dir)
        if not os.path.exists(ntfy_path):
            continue
        config = {}
        try:
            with open(ntfy_path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped or stripped.startswith(("#", ";")):
                        continue
                    if "=" in stripped:
                        key, value = stripped.split("=", 1)
                        config[key.strip().lower()] = value.strip()
                    elif "secretword" not in config:
                        config["secretword"] = stripped
        except OSError:
            continue
        if config.get("secretword", "").strip():
            return config
    return {}


def send_ntfy_notification(root_dir, tools_dir, title, message):
    config = read_ntfy_config(root_dir, tools_dir)
    secret_word = config.get("secretword", "").strip()
    if not secret_word:
        return False
    pc_name = config.get("pcname", "").strip() or "this PC"
    request = urllib.request.Request(
        f"https://ntfy.sh/{urllib.parse.quote(secret_word, safe='')}",
        data=f"{message}\nPC: {pc_name}".encode("utf-8"),
        headers={"Title": title, "Tags": "movie_camera", "Priority": "default"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        print("[Dispatch] ntfy notification sent.")
        return True
    except Exception:
        return False


def main():
    # --- Configuration ---
    script_path = os.path.abspath(__file__)
    tools_dir = os.path.dirname(script_path)
    root_dir = os.path.dirname(tools_dir)
    
    input_dir = os.path.join(root_dir, "videos-input")
    output_dir = os.path.join(root_dir, "videos-output")
    
    os.makedirs(input_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)

    # --- Dispatcher-only options ---
    raw_args = sys.argv[1:]
    use_avx512 = False
    input_args = []
    # Maps "--fast-params" / "--final-params" to a preset number pulled from a numeric
    # FAST_SPEED / FINAL_SPEED.  The speed flag itself is dropped for that pass:
    # SVT-AV1-Essential gives --speed priority over --preset, so passing both would
    # silently discard the preset.
    preset_for_params = {}
    # A hand-edited batch file may already set --preset in a pass's params; that wins.
    given_params = {}
    for pos, arg in enumerate(raw_args):
        if arg in SPEED_TO_PARAMS.values() and pos + 1 < len(raw_args):
            given_params[arg] = raw_args[pos + 1]
    idx = 0
    while idx < len(raw_args):
        arg = raw_args[idx]
        if arg == "--avx512":
            use_avx512 = True
            idx += 1
            continue
        if arg in SPEED_TO_PARAMS and idx + 1 < len(raw_args):
            preset = parse_numeric_speed(raw_args[idx + 1].strip())
            if preset is not None:
                params_flag = SPEED_TO_PARAMS[arg]
                if "--preset" in given_params.get(params_flag, "").split():
                    print(f"[Dispatch] {params_flag} already sets --preset; "
                          f"ignoring {arg} {preset}.")
                else:
                    preset_for_params[params_flag] = preset
                    print(f"[Dispatch] {arg} {preset} is an unnamed preset; "
                          f"passing it as --preset {preset}.")
                idx += 2
                continue
        input_args.append(arg)
        idx += 1

    # --- Setup Tools in Input Folder (Silent) ---
    # Copy the worker script and required tools directly to the videos-input folder
    tools_to_copy = ["Auto-Boost-Essential.py", "ffms2.dll"]
    for tool in tools_to_copy:
        src = os.path.join(tools_dir, tool)
        dst = os.path.join(input_dir, tool)
        if os.path.exists(src):
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass
    copy_svt_encoder(tools_dir, input_dir, use_avx512)

    # --- Scan for Files (Silent) ---
    extensions = ('.mp4', '.mkv', '.m2ts')
    files_to_process = []
    
    if os.path.exists(input_dir):
        for f in os.listdir(input_dir):
            if f.lower().endswith(extensions) and os.path.isfile(os.path.join(input_dir, f)):
                if "-output" in f: 
                    continue
                files_to_process.append(os.path.join(input_dir, f))
    
    files_to_process = list(set(files_to_process))
    
    if not files_to_process:
        print("[Dispatch] No video files found to process.")
        sys.exit(0)

    # --- Processing Loop ---
    mediainfo_exe = os.path.join(tools_dir, "MediaInfo_CLI", "MediaInfo.exe")
    python_exe = sys.executable 
    main_script_target = os.path.join(input_dir, "Auto-Boost-Essential.py")

    for file_path in files_to_process:
        filename = os.path.basename(file_path)
        name, ext = os.path.splitext(filename)

        # --- CHECK: Output Exists ---
        # Checks if [Filename]-output.mkv already exists in the output directory
        expected_output = os.path.join(output_dir, f"{name}-output.mkv")
        
        # Also check for -source-output in case previous runs left it that way
        expected_output_alt = os.path.join(output_dir, f"{name}-source-output.mkv")

        if os.path.exists(expected_output):
            print(f"[Dispatch] Skipping {filename}: Output file already exists -> {os.path.basename(expected_output)}")
            continue
        elif os.path.exists(expected_output_alt):
            print(f"[Dispatch] Skipping {filename}: Output file already exists -> {os.path.basename(expected_output_alt)}")
            continue
        
        # --- UI Update ---
        # Handle the display name cleanly (remove -source from the end of the name if present)
        name_root = name 
        if name_root.endswith("-source"):
            display_name = name_root[:-7] + ext
        else:
            display_name = filename.replace("-source", "") # Fallback for mid-string occurrences
        
        print("Starting Auto-Boost-Essential Dispatch...")
        print(f"Current file: {display_name}")
        print("-" * 79)
        sys.stdout.flush()

        # 1. Color Space Detection (Silent)
        is_bt709 = False
        is_bt601 = False
        f_prim_709 = False; f_trans_709 = False; f_mat_709 = False
        f_prim_601 = False; f_trans_601 = False; f_mat_601 = False
        
        if os.path.exists(mediainfo_exe) and os.path.exists(file_path):
            try:
                cmd = [mediainfo_exe, file_path]
                result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='ignore')
                if result.returncode == 0:
                    for line in result.stdout.splitlines():
                        if ":" not in line: continue
                        key, value = line.split(":", 1)
                        key = key.strip(); value = value.strip()
                        if key == "Color primaries":
                            if value == "BT.709": f_prim_709 = True
                            elif "BT.601" in value: f_prim_601 = True
                        elif key == "Transfer characteristics":
                            if value == "BT.709": f_trans_709 = True
                            elif "BT.601" in value: f_trans_601 = True
                        elif key == "Matrix coefficients":
                            if value == "BT.709": f_mat_709 = True
                            elif "BT.601" in value: f_mat_601 = True
                    
                    if f_prim_709 and f_trans_709 and f_mat_709:
                        is_bt709 = True
                    elif f_prim_601 and f_trans_601 and f_mat_601:
                        is_bt601 = True
            except Exception:
                pass

        # 2. Construct Command
        final_cmd = [python_exe, main_script_target]
        bt709_flags = " --color-primaries 1 --transfer-characteristics 1 --matrix-coefficients 1"
        bt601_flags = " --color-primaries 6 --transfer-characteristics 6 --matrix-coefficients 6"
        current_flags = ""
        if is_bt709: current_flags = bt709_flags
        elif is_bt601: current_flags = bt601_flags
        
        final_cmd.extend(["-i", filename])
        skip_next = False
        for idx, arg in enumerate(input_args):
            if skip_next:
                skip_next = False
                continue
            
            # Filter out arguments that Auto-Boost-Essential doesn't understand
            if arg == "--photon-noise":
                skip_next = True
                continue
                
            if arg in ("-i", "--input"):
                if idx + 1 < len(input_args): skip_next = True
                continue
            if arg in ("--fast-params", "--final-params"):
                final_cmd.append(arg)
                param_str = ""
                if idx + 1 < len(input_args):
                    param_str = input_args[idx + 1]
                    skip_next = True
                preset = preset_for_params.get(arg)
                # A hand-edited batch file may already carry its own --preset; leave it be.
                if preset is not None and "--preset" not in param_str.split():
                    param_str = f"{param_str} --preset {preset}".strip()
                if current_flags: param_str += current_flags
                final_cmd.append(param_str)
            else:
                final_cmd.append(arg)

        # A numeric speed with no matching params flag on the command line still needs
        # somewhere to put its --preset.
        for params_flag, preset in preset_for_params.items():
            if params_flag not in final_cmd:
                final_cmd.extend([params_flag, f"--preset {preset}{current_flags}"])

        # essential-runner.py starts Auto-Boost-Essential.py unchanged and prints the
        # fast pass size and bitrate once stage 1 is done. The fast pass is written to
        # the script's temp folder: --temp if given, otherwise videos-input\<name>.
        temp_dir = os.path.join(input_dir, name)
        for flag in ("-t", "--temp"):
            if flag in final_cmd[2:-1]:
                temp_dir = os.path.join(input_dir, final_cmd[final_cmd.index(flag, 2) + 1])
        fast_pass_file = os.path.join(temp_dir, f"{name}_fastpass.ivf")
        final_cmd[1:2] = [os.path.join(tools_dir, "essential-runner.py"), fast_pass_file, main_script_target]

        # 3. Execute Auto-Boost (Silent Dispatch)
        # We rely on Auto-Boost-Essential.py's own progress bars for visibility
        encoding_success = False
        try:
            sys.stdout.flush()
            with keep.running():
                subprocess.check_call(final_cmd, cwd=input_dir)
            encoding_success = True
        except subprocess.CalledProcessError:
            print("[Dispatch] Encoding failed for this file.")
        except Exception as e:
            print(f"[Dispatch] Execution error: {e}")

        if not encoding_success:
            send_ntfy_notification(root_dir, tools_dir, "Auto-Boost encode failed", "An encode failed.")

        if encoding_success:
            # 4. External Scripts
            mux_script = os.path.join(tools_dir, "mux.py")
            tag_script = os.path.join(tools_dir, "tag.py")
            generated_output = os.path.join(input_dir, f"{name}-output.mkv")
            
            print("[Dispatch] Starting Muxing Process...")
            mux_success = False
            try:
                # Muxing output is allowed to pass through (it handles its own formatting)
                subprocess.run([python_exe, mux_script], cwd=input_dir, check=True)
                if not os.path.isfile(generated_output):
                    raise FileNotFoundError(
                        f"Mux completed without creating {os.path.basename(generated_output)}"
                    )
                mux_success = True
            except subprocess.CalledProcessError as e:
                print(f"[Dispatch] Muxing failed with exit code {e.returncode}; output was not moved.")
            except Exception as e:
                print(f"[Dispatch] Mux error: {e}")

            if mux_success:
                print("[Dispatch] Starting Tagging Process...")
                try:
                    for ivf in glob.glob(os.path.join(input_dir, "*.ivf")):
                        os.remove(ivf)
                    # Tagging is silent
                    subprocess.run([python_exe, tag_script], cwd=input_dir, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:
                    print(f"[Dispatch] Tag error: {e}")

                # 5. Move this file's verified output only.
                out_name = os.path.basename(generated_output)
                try:
                    destination = os.path.join(output_dir, out_name)
                    shutil.move(generated_output, destination)
                    print(f"[Dispatch] Output ready: {destination}")
                except Exception as e:
                    print(f"[Dispatch] Error moving output: {e}")

    send_ntfy_notification(root_dir, tools_dir, "Auto-Boost encode complete",
                           "All queued encodes are complete.")

    # --- Final Cleanup ---
    print("[Dispatch] All files processed. Running Cleanup...")
    cleanup_script = os.path.join(tools_dir, "cleanup.py")
    try:
        # Cleanup is silent
        subprocess.run([python_exe, cleanup_script], cwd=root_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[Dispatch] Cleanup error: {e}")
        
    print("[Dispatch] Done.")

if __name__ == "__main__":
    main()