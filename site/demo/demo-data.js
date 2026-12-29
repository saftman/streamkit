/* Synthetic data for the public StreamKit demo. Do not use as real configuration. */
window.STREAMKIT_DEMO_DATA = {
  "base_time": 1798385106.8435333,
  "history": [
    {
      "id": 2,
      "started_at": "2026-01-13T16:30:00+00:00",
      "ended_at": "2026-01-13T17:15:00+00:00",
      "duration_seconds": 2700,
      "title": "Demo: mobile relay walk",
      "notes": "Synthetic session with two short dropouts.",
      "avg_bitrate_kbps": 3700,
      "min_bitrate_kbps": 2400,
      "max_bitrate_kbps": 4600,
      "disconnect_count": 2,
      "disconnected_seconds": 9.5,
      "recovery_seconds": 5,
      "created_at": "2026-01-13T16:30:00+00:00"
    },
    {
      "id": 1,
      "started_at": "2026-01-12T18:00:00+00:00",
      "ended_at": "2026-01-12T19:00:00+00:00",
      "duration_seconds": 3600,
      "title": "Demo: studio ingest check",
      "notes": "Synthetic session with steady bitrate.",
      "avg_bitrate_kbps": 4200,
      "min_bitrate_kbps": 3900,
      "max_bitrate_kbps": 4500,
      "disconnect_count": 0,
      "disconnected_seconds": 0,
      "recovery_seconds": null,
      "created_at": "2026-01-12T18:00:00+00:00"
    }
  ],
  "state": {
    "version": 1,
    "revision": 3,
    "generated_at": 1798385106.8435333,
    "authoritative": "streamkit-local-server",
    "sync": {
      "transport": "sse",
      "events_path": "/api/events",
      "heartbeat_seconds": 10.0
    },
    "health": {
      "status": "ok",
      "version": "1.0.0",
      "pid": 4242,
      "uptime_seconds": 3560.0,
      "python_version": "3.12.4",
      "platform": "Demo environment (synthetic Windows x64)",
      "disk": {
        "path": "Demo workspace (synthetic)",
        "total_bytes": 512000000000,
        "used_bytes": 390000000000,
        "free_bytes": 122000000000
      }
    },
    "setup": {
      "configured": true,
      "config": {
        "deployment": "local",
        "source": "obs",
        "preferred_protocol": "rtmp",
        "advertise_host": "127.0.0.1",
        "listen_host": "0.0.0.0",
        "rtmp_port": 1935,
        "srt_port": 8890,
        "srt_min_latency_ms": 120,
        "api_port": 9997,
        "metrics_port": 9998,
        "stream_key_masked": "*******************3a9c",
        "stream_key_configured": true,
        "backup_stream_key_masked": "******************8d4e",
        "obs_host": "127.0.0.1",
        "obs_port": 4455,
        "obs_tls": false,
        "obs_password_configured": true,
        "live_scene": "Live",
        "brb_scene": "BRB",
        "connection_lost_scene": "Signal Lost",
        "reconnecting_scene": "Reconnecting",
        "low_bitrate_kbps": 1800.0,
        "recovery_delay_s": 3.0,
        "completed_steps": [
          "deployment",
          "source",
          "ingest",
          "obs",
          "automation",
          "verify"
        ],
        "verified_at": 1798383305.924
      },
      "progress": {
        "steps": [
          {
            "key": "deployment",
            "title": "Choose deployment type",
            "complete": true
          },
          {
            "key": "source",
            "title": "Choose streaming source",
            "complete": true
          },
          {
            "key": "ingest",
            "title": "Configure ingest",
            "complete": true
          },
          {
            "key": "obs",
            "title": "Connect OBS",
            "complete": true
          },
          {
            "key": "automation",
            "title": "Configure automation",
            "complete": true
          },
          {
            "key": "verify",
            "title": "Verify setup",
            "complete": true
          }
        ],
        "completed": 6,
        "total": 6,
        "percent": 100
      },
      "endpoints": {
        "primary": {
          "name": "*******************3a9c",
          "rtmp_url": "rtmp://127.0.0.1:1935/*******************3a9c",
          "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
          "obs_stream_key": "*******************3a9c",
          "srt_url": "srt://127.0.0.1:8890?streamid=publish:*******************3a9c&latency=120",
          "srt_host": "127.0.0.1",
          "srt_port": 8890,
          "srt_latency_ms": 120,
          "rtmp_port": 1935
        },
        "backup": {
          "name": "******************8d4e",
          "rtmp_url": "rtmp://127.0.0.1:1935/******************8d4e",
          "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
          "obs_stream_key": "******************8d4e",
          "srt_url": "srt://127.0.0.1:8890?streamid=publish:******************8d4e&latency=120",
          "srt_host": "127.0.0.1",
          "srt_port": 8890,
          "srt_latency_ms": 120,
          "rtmp_port": 1935
        }
      },
      "obs_ws_url": "ws://127.0.0.1:4455",
      "deployment_instructions": [
        "Install MediaMTX on this computer and start it with the generated mediamtx.yml.",
        "The dashboard is local only. Keep it on 127.0.0.1; do not expose port 8765 to the internet.",
        "A phone or hardware encoder on the same Wi-Fi needs this computer's LAN address, for example 192.168.1.20, not 127.0.0.1.",
        "Allow the RTMP and SRT ports in the firewall on this computer."
      ],
      "options": {
        "deployments": [
          {
            "key": "local",
            "label": "Run on this computer",
            "description": "Install MediaMTX and StreamKit on the computer you use for streaming.",
            "guide": "docs/guides/windows-home-hosting.md"
          },
          {
            "key": "home_server",
            "label": "Home server",
            "description": "Run MediaMTX on a home server or small computer on your network.",
            "guide": "docs/guides/windows-home-hosting.md"
          },
          {
            "key": "vps",
            "label": "VPS or cloud server",
            "description": "Run MediaMTX on a Linux VPS with a public address.",
            "guide": "docs/guides/linux-vps-hosting.md"
          },
          {
            "key": "hybrid",
            "label": "Hybrid setup",
            "description": "Run MediaMTX on a server or home server and stream with OBS on another computer.",
            "guide": "docs/guides/first-stream.md"
          }
        ],
        "sources": [
          {
            "key": "smartphone",
            "label": "Smartphone",
            "description": "Use Moblin, Larix Broadcaster or another phone encoder with RTMP or SRT.",
            "default_protocol": "srt",
            "encoder_profiles": [
              "moblin",
              "larix",
              "generic-rtmp-srt"
            ],
            "guide": "docs/guides/smartphone-encoder.md"
          },
          {
            "key": "hardware_encoder",
            "label": "Hardware encoder",
            "description": "Use a dedicated hardware encoder that supports RTMP or SRT.",
            "default_protocol": "srt",
            "encoder_profiles": [
              "generic-rtmp-srt"
            ],
            "guide": "docs/guides/smartphone-encoder.md"
          },
          {
            "key": "obs",
            "label": "OBS Studio",
            "description": "Send OBS Studio to the relay with a Custom RTMP or SRT output.",
            "default_protocol": "rtmp",
            "encoder_profiles": [
              "obs"
            ],
            "guide": "docs/guides/obs-configuration.md"
          },
          {
            "key": "custom_srt",
            "label": "Custom SRT source",
            "description": "Use any encoder that accepts an srt:// publish URL.",
            "default_protocol": "srt",
            "encoder_profiles": [
              "generic-rtmp-srt"
            ],
            "guide": "docs/guides/smartphone-encoder.md"
          },
          {
            "key": "custom_rtmp",
            "label": "Custom RTMP source",
            "description": "Use any encoder that accepts an rtmp:// server URL and stream key.",
            "default_protocol": "rtmp",
            "encoder_profiles": [
              "generic-rtmp-srt"
            ],
            "guide": "docs/guides/obs-configuration.md"
          }
        ],
        "protocols": [
          "rtmp",
          "srt"
        ],
        "steps": [
          {
            "key": "deployment",
            "title": "Choose deployment type"
          },
          {
            "key": "source",
            "title": "Choose streaming source"
          },
          {
            "key": "ingest",
            "title": "Configure ingest"
          },
          {
            "key": "obs",
            "title": "Connect OBS"
          },
          {
            "key": "automation",
            "title": "Configure automation"
          },
          {
            "key": "verify",
            "title": "Verify setup"
          }
        ]
      }
    },
    "setup_error": null,
    "servers": [
      {
        "id": "demo-mediamtx",
        "name": "Living-room MediaMTX relay",
        "type": "mediamtx",
        "host": "127.0.0.1",
        "port": 9997,
        "role": "ingest",
        "enabled": true,
        "notes": "",
        "created_at": "2026-12-27T15:25:06+00:00",
        "updated_at": "2026-12-27T15:25:06+00:00"
      },
      {
        "id": "demo-obs",
        "name": "Stream PC OBS",
        "type": "obs",
        "host": "127.0.0.1",
        "port": 4455,
        "role": "encoder",
        "enabled": true,
        "notes": "",
        "created_at": "2026-12-27T15:25:06+00:00",
        "updated_at": "2026-12-27T15:25:06+00:00"
      },
      {
        "id": "demo-backup",
        "name": "Backup SRT gateway",
        "type": "srt",
        "host": "backup.example.test",
        "port": 8890,
        "role": "backup",
        "enabled": true,
        "notes": "",
        "created_at": "2026-12-27T15:25:06+00:00",
        "updated_at": "2026-12-27T15:25:06+00:00"
      }
    ],
    "servers_error": null,
    "alerts": {
      "items": [
        {
          "id": "demo-alert-obs",
          "type": "service_unavailable",
          "severity": "warning",
          "message": "OBS scene discovery timed out once. Retry succeeded.",
          "timestamp": 1798384325.924,
          "source": "OBS WebSocket",
          "dedupe_key": null,
          "metrics": {},
          "acknowledged": false,
          "acknowledged_at": null
        },
        {
          "id": "demo-alert-reconnected",
          "type": "reconnected",
          "severity": "info",
          "message": "Encoder reconnected to the primary ingest.",
          "timestamp": 1798384565.924,
          "source": "MediaMTX",
          "dedupe_key": null,
          "metrics": {},
          "acknowledged": false,
          "acknowledged_at": null
        },
        {
          "id": "demo-alert-low-bitrate",
          "type": "low_bitrate",
          "severity": "warning",
          "message": "Incoming bitrate dropped below 1800 kbps.",
          "timestamp": 1798384990.924,
          "source": "MediaMTX",
          "dedupe_key": null,
          "metrics": {
            "bitrate_kbps": 1420
          },
          "acknowledged": false,
          "acknowledged_at": null
        }
      ],
      "unread_count": 3,
      "error": null
    },
    "monitoring": {
      "status": "measured",
      "note": "Synthetic demo telemetry from the local relay API.",
      "api_url": "http://127.0.0.1:9997/v3/paths/list",
      "paths": [
        {
          "name": "****9c",
          "role": "primary",
          "ready": true,
          "available": true,
          "bytes_received": 962150400,
          "bytes_sent": 961871872,
          "reader_count": 1,
          "inbound_frames_in_error": 0,
          "source_type": "rtmpConn",
          "tracks": [
            "H264",
            "AAC"
          ],
          "incoming_bitrate_kbps": 3420.0,
          "outgoing_bitrate_kbps": 3398.0,
          "is_active": true
        }
      ],
      "primary_ready": true,
      "backup_ready": false,
      "bitrate_kbps": 3420.0,
      "outgoing_bitrate_kbps": 3398.0,
      "quality": {
        "status": "stable",
        "label": "Stable",
        "basis": "Measured 3420 kbps is above the configured 1800 kbps threshold."
      },
      "started_at": 1798381545.924,
      "uptime_seconds": 3560.0,
      "active_ingest": "primary",
      "error_code": null,
      "updated_at": 1798385105.924
    },
    "stream": {
      "status": "live",
      "status_label": "Live",
      "measured": true,
      "source": "MediaMTX API",
      "note": "Synthetic demo telemetry: 3,420 kbps incoming from the primary ingest.",
      "bitrate_kbps": 3420.0,
      "outgoing_bitrate_kbps": 3398.0,
      "active_source": "*******************3a9c",
      "active_ingest": "primary",
      "started_at": 1798381545.924,
      "uptime_seconds": 3560.0,
      "quality": {
        "status": "stable",
        "label": "Stable",
        "basis": "Measured 3420 kbps is above the configured 1800 kbps threshold."
      },
      "last_updated": 1798385105.924,
      "stale": false
    },
    "obs": {
      "connected": true,
      "status": "connected",
      "status_label": "Connected",
      "scenes": [
        "Live",
        "BRB",
        "Signal Lost",
        "Reconnecting"
      ],
      "current_scene": "Live",
      "version": "5.5.0",
      "checked_at": 1798385085.924,
      "stale": false,
      "error": null,
      "error_code": null,
      "control_supported": false,
      "note": "Synthetic demo probe. Live scene switching is not connected yet."
    },
    "automation": {
      "enabled": true,
      "manual_override": null,
      "status": "automatic",
      "status_label": "Armed",
      "scene_map": {
        "starting": "Reconnecting",
        "live": "Live",
        "degraded": "Ingest Low-bitrate",
        "reconnecting": "Signal Lost",
        "failover": "Live",
        "brb": "BRB",
        "stopped": "Stream Ended"
      },
      "thresholds": {
        "low_bitrate_kbps": 1800.0,
        "recovery_delay_s": 3.0
      },
      "transport_connected": false,
      "note": "Automation settings and manual overrides are synced. Live OBS scene switching is not connected yet.",
      "updated_at": null
    },
    "sources": [
      {
        "id": "primary",
        "label": "Primary ingest",
        "source_type": "obs",
        "protocol": "rtmp",
        "rtmp_url": "rtmp://127.0.0.1:1935/*******************3a9c",
        "srt_url": "srt://127.0.0.1:8890?streamid=publish:*******************3a9c&latency=120",
        "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
        "obs_stream_key": "*******************3a9c",
        "ready": true
      },
      {
        "id": "backup",
        "label": "Backup ingest",
        "source_type": "obs",
        "protocol": "rtmp",
        "rtmp_url": "rtmp://127.0.0.1:1935/******************8d4e",
        "srt_url": "srt://127.0.0.1:8890?streamid=publish:******************8d4e&latency=120",
        "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
        "obs_stream_key": "******************8d4e",
        "ready": false
      }
    ],
    "settings": {
      "stream_target": "Twitch",
      "available_targets": [
        "Twitch",
        "YouTube",
        "Custom RTMP/SRT"
      ],
      "ingests": [
        {
          "id": "ingest-1",
          "name": "Ingest 1",
          "configured": false,
          "masked_url": "",
          "scheme": "",
          "host": ""
        },
        {
          "id": "ingest-2",
          "name": "Ingest 2",
          "configured": false,
          "masked_url": "",
          "scheme": "",
          "host": ""
        },
        {
          "id": "ingest-3",
          "name": "Ingest 3",
          "configured": false,
          "masked_url": "",
          "scheme": "",
          "host": ""
        }
      ],
      "updated_at": null
    },
    "recordings": {
      "status": "unavailable",
      "items": [],
      "note": "Recording control is not available in this build."
    },
    "plugins": {
      "status": "planned",
      "items": [],
      "note": "The plugin system is not implemented yet. External integrations remain extension points for contributors."
    },
    "activity": [
      {
        "revision": 3,
        "at": 1798385106.5233433,
        "type": "servers.updated",
        "message": "Demo synthetic state prepared."
      },
      {
        "revision": 2,
        "at": 1798385085.924,
        "type": "obs.probe",
        "message": "OBS connection test succeeded."
      }
    ]
  },
  "setup": {
    "configured": true,
    "config": {
      "deployment": "local",
      "source": "obs",
      "preferred_protocol": "rtmp",
      "advertise_host": "127.0.0.1",
      "listen_host": "0.0.0.0",
      "rtmp_port": 1935,
      "srt_port": 8890,
      "srt_min_latency_ms": 120,
      "api_port": 9997,
      "metrics_port": 9998,
      "stream_key_masked": "*******************3a9c",
      "stream_key_configured": true,
      "backup_stream_key_masked": "******************8d4e",
      "obs_host": "127.0.0.1",
      "obs_port": 4455,
      "obs_tls": false,
      "obs_password_configured": true,
      "live_scene": "Live",
      "brb_scene": "BRB",
      "connection_lost_scene": "Signal Lost",
      "reconnecting_scene": "Reconnecting",
      "low_bitrate_kbps": 1800.0,
      "recovery_delay_s": 3.0,
      "completed_steps": [
        "deployment",
        "source",
        "ingest",
        "obs",
        "automation",
        "verify"
      ],
      "verified_at": 1798383305.924
    },
    "progress": {
      "steps": [
        {
          "key": "deployment",
          "title": "Choose deployment type",
          "complete": true
        },
        {
          "key": "source",
          "title": "Choose streaming source",
          "complete": true
        },
        {
          "key": "ingest",
          "title": "Configure ingest",
          "complete": true
        },
        {
          "key": "obs",
          "title": "Connect OBS",
          "complete": true
        },
        {
          "key": "automation",
          "title": "Configure automation",
          "complete": true
        },
        {
          "key": "verify",
          "title": "Verify setup",
          "complete": true
        }
      ],
      "completed": 6,
      "total": 6,
      "percent": 100
    },
    "endpoints": {
      "primary": {
        "name": "*******************3a9c",
        "rtmp_url": "rtmp://127.0.0.1:1935/*******************3a9c",
        "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
        "obs_stream_key": "*******************3a9c",
        "srt_url": "srt://127.0.0.1:8890?streamid=publish:*******************3a9c&latency=120",
        "srt_host": "127.0.0.1",
        "srt_port": 8890,
        "srt_latency_ms": 120,
        "rtmp_port": 1935
      },
      "backup": {
        "name": "******************8d4e",
        "rtmp_url": "rtmp://127.0.0.1:1935/******************8d4e",
        "obs_rtmp_server": "rtmp://127.0.0.1:1935/",
        "obs_stream_key": "******************8d4e",
        "srt_url": "srt://127.0.0.1:8890?streamid=publish:******************8d4e&latency=120",
        "srt_host": "127.0.0.1",
        "srt_port": 8890,
        "srt_latency_ms": 120,
        "rtmp_port": 1935
      }
    },
    "obs_ws_url": "ws://127.0.0.1:4455",
    "deployment_instructions": [
      "Install MediaMTX on this computer and start it with the generated mediamtx.yml.",
      "The dashboard is local only. Keep it on 127.0.0.1; do not expose port 8765 to the internet.",
      "A phone or hardware encoder on the same Wi-Fi needs this computer's LAN address, for example 192.168.1.20, not 127.0.0.1.",
      "Allow the RTMP and SRT ports in the firewall on this computer."
    ],
    "options": {
      "deployments": [
        {
          "key": "local",
          "label": "Run on this computer",
          "description": "Install MediaMTX and StreamKit on the computer you use for streaming.",
          "guide": "docs/guides/windows-home-hosting.md"
        },
        {
          "key": "home_server",
          "label": "Home server",
          "description": "Run MediaMTX on a home server or small computer on your network.",
          "guide": "docs/guides/windows-home-hosting.md"
        },
        {
          "key": "vps",
          "label": "VPS or cloud server",
          "description": "Run MediaMTX on a Linux VPS with a public address.",
          "guide": "docs/guides/linux-vps-hosting.md"
        },
        {
          "key": "hybrid",
          "label": "Hybrid setup",
          "description": "Run MediaMTX on a server or home server and stream with OBS on another computer.",
          "guide": "docs/guides/first-stream.md"
        }
      ],
      "sources": [
        {
          "key": "smartphone",
          "label": "Smartphone",
          "description": "Use Moblin, Larix Broadcaster or another phone encoder with RTMP or SRT.",
          "default_protocol": "srt",
          "encoder_profiles": [
            "moblin",
            "larix",
            "generic-rtmp-srt"
          ],
          "guide": "docs/guides/smartphone-encoder.md"
        },
        {
          "key": "hardware_encoder",
          "label": "Hardware encoder",
          "description": "Use a dedicated hardware encoder that supports RTMP or SRT.",
          "default_protocol": "srt",
          "encoder_profiles": [
            "generic-rtmp-srt"
          ],
          "guide": "docs/guides/smartphone-encoder.md"
        },
        {
          "key": "obs",
          "label": "OBS Studio",
          "description": "Send OBS Studio to the relay with a Custom RTMP or SRT output.",
          "default_protocol": "rtmp",
          "encoder_profiles": [
            "obs"
          ],
          "guide": "docs/guides/obs-configuration.md"
        },
        {
          "key": "custom_srt",
          "label": "Custom SRT source",
          "description": "Use any encoder that accepts an srt:// publish URL.",
          "default_protocol": "srt",
          "encoder_profiles": [
            "generic-rtmp-srt"
          ],
          "guide": "docs/guides/smartphone-encoder.md"
        },
        {
          "key": "custom_rtmp",
          "label": "Custom RTMP source",
          "description": "Use any encoder that accepts an rtmp:// server URL and stream key.",
          "default_protocol": "rtmp",
          "encoder_profiles": [
            "generic-rtmp-srt"
          ],
          "guide": "docs/guides/obs-configuration.md"
        }
      ],
      "protocols": [
        "rtmp",
        "srt"
      ],
      "steps": [
        {
          "key": "deployment",
          "title": "Choose deployment type"
        },
        {
          "key": "source",
          "title": "Choose streaming source"
        },
        {
          "key": "ingest",
          "title": "Configure ingest"
        },
        {
          "key": "obs",
          "title": "Connect OBS"
        },
        {
          "key": "automation",
          "title": "Configure automation"
        },
        {
          "key": "verify",
          "title": "Verify setup"
        }
      ]
    }
  }
};
