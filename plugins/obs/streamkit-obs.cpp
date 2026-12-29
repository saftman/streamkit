// SPDX-License-Identifier: GPL-2.0-or-later
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <obs-module.h>
#include <obs-frontend-api.h>

#include <filesystem>
#include <memory>
#include <string>

OBS_DECLARE_MODULE()
OBS_MODULE_AUTHOR("StreamKit contributors")

MODULE_EXPORT const char *obs_module_name(void) { return "StreamKit Phone"; }
MODULE_EXPORT const char *obs_module_description(void)
{
    return "Add the local StreamKit SRT feed to the current OBS scene.";
}

namespace {
using Data = std::unique_ptr<obs_data_t, decltype(&obs_data_release)>;
using Source = std::unique_ptr<obs_source_t, decltype(&obs_source_release)>;
constexpr char input_name[] = "StreamKit Phone";
obs_hotkey_id shortcut = OBS_INVALID_HOTKEY_ID;

void notify(const wchar_t *message)
{
    MessageBoxW(static_cast<HWND>(obs_frontend_get_main_window_handle()), message,
                L"StreamKit Phone", MB_OK | MB_ICONINFORMATION);
}

// Only construct loopback SRT reads. Never import a URL or publishing service.
std::string read_input()
{
    wchar_t home[32768];
    const auto len = GetEnvironmentVariableW(L"USERPROFILE", home, 32768);
    if (!len || len >= 32768)
        return {};
    auto file = std::filesystem::path(home) / L".streamkit" / L"setup.json";
    std::error_code ec;
    if (!std::filesystem::is_regular_file(file, ec) || std::filesystem::file_size(file, ec) > 65536 || ec)
        return {};
    Data config(obs_data_create_from_json_file(file.u8string().c_str()), obs_data_release);
    if (!config || obs_data_get_int(config.get(), "version") != 1)
        return {};
    const std::string deployment = obs_data_get_string(config.get(), "deployment");
    const std::string key = obs_data_get_string(config.get(), "stream_key");
    const auto port = obs_data_get_int(config.get(), "srt_port");
    if (deployment != "local" || port < 1 || port > 65535 || key.empty() || key.size() > 64 ||
        key.front() == '-' || key.front() == '_' ||
        key.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") != std::string::npos)
        return {};
    return "srt://127.0.0.1:" + std::to_string(port) + "?streamid=read:" + key;
}

void connect_phone(void *) noexcept
{
    try {
        if (obs_frontend_streaming_active() || obs_frontend_recording_active() ||
            obs_frontend_replay_buffer_active() || obs_frontend_virtualcam_active()) {
            notify(L"Stop streaming, recording, virtual camera and replay buffer before adding a source.");
            return;
        }
        Source current(obs_frontend_get_current_scene(), obs_source_release);
        obs_scene_t *scene = current ? obs_scene_from_source(current.get()) : nullptr;
        if (!scene) {
            notify(L"Select a scene first.");
            return;
        }
        Source existing(obs_get_source_by_name(input_name), obs_source_release);
        if (existing) {
            notify(L"StreamKit Phone already exists. Use Add Existing in OBS to reuse it. "
                   L"Remove the old source first if you changed the port or key.");
            return;
        }
        const auto url = read_input();
        if (url.empty()) {
            notify(L"Save a local StreamKit setup in your default profile first. "
                   L"Open Connect and choose IRL Pro to OBS.");
            return;
        }
        Data settings(obs_data_create(), obs_data_release);
        if (!settings) {
            notify(L"Could not allocate Media Source settings.");
            return;
        }
        obs_data_set_bool(settings.get(), "is_local_file", false);
        obs_data_set_string(settings.get(), "input", url.c_str());
        obs_data_set_bool(settings.get(), "restart_on_activate", true);
        obs_data_set_int(settings.get(), "reconnect_delay_sec", 2);
        Source source(obs_source_create("ffmpeg_source", input_name, settings.get(), nullptr), obs_source_release);
        auto *item = source ? obs_scene_add(scene, source.get()) : nullptr;
        if (!item) {
            notify(L"Could not add a Media Source. Check that the OBS FFmpeg module is available.");
            return;
        }
        obs_video_info video{};
        if (obs_get_video_info(&video)) {
            vec2 bounds{};
            bounds.x = static_cast<float>(video.base_width);
            bounds.y = static_cast<float>(video.base_height);
            obs_sceneitem_set_bounds_type(item, OBS_BOUNDS_SCALE_INNER);
            obs_sceneitem_set_bounds(item, &bounds);
        }
    } catch (...) {
        notify(L"Cannot read the local StreamKit setup. Check your profile and try again.");
    }
}

void on_hotkey(void *, obs_hotkey_id, obs_hotkey_t *, bool pressed)
{
    if (pressed)
        obs_queue_task(OBS_TASK_UI, connect_phone, nullptr, false);
}
} // namespace

bool obs_module_load(void)
{
    obs_frontend_add_tools_menu_item("StreamKit: Add phone input", connect_phone, nullptr);
    shortcut = obs_hotkey_register_frontend("streamkit.connect_phone", "StreamKit: Add phone input", on_hotkey, nullptr);
    return true;
}

void obs_module_unload(void)
{
    if (shortcut != OBS_INVALID_HOTKEY_ID)
        obs_hotkey_unregister(shortcut);
}
