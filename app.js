const playlistForm = document.getElementById("playlist-form");
const playlistUrlInput = document.getElementById("playlist-url");
const playlistTitle = document.getElementById("playlist-title");
const playlistMeta = document.getElementById("playlist-meta");
const trackList = document.getElementById("track-list");
const downloadButton = document.getElementById("download-zip");
const playlistCover = document.getElementById("playlist-cover");
const statusMessage = document.getElementById("status-message");
const loadButton = document.getElementById("load-button");

const playlistProviders = {
  spotify: {
    name: "Spotify",
    color: "linear-gradient(135deg, #1db954, #169c46)",
    icon: "🎵",
  },
  youtube: {
    name: "YouTube",
    color: "linear-gradient(135deg, #ff4d4d, #ff9a3c)",
    icon: "▶️",
  },
  ytmusic: {
    name: "YouTube Music",
    color: "linear-gradient(135deg, #ff6b6b, #c084fc)",
    icon: "🎧",
  },
};

const knownHosts = ["spotify", "youtube.com", "youtu.be", "music.youtube.com"];
let activeUrl = "";

const guessProvider = (url) => {
  const lowerUrl = url.toLowerCase();
  if (lowerUrl.includes("music.youtube")) {
    return "ytmusic";
  }
  if (lowerUrl.includes("youtu")) {
    return "youtube";
  }
  if (lowerUrl.includes("spotify")) {
    return "spotify";
  }
  return "spotify";
};

const buildTrackRow = (track, index) => {
  const item = document.createElement("li");
  const title = document.createElement("div");
  const artist = track.artist || "Unknown artist";
  title.innerHTML = `<strong>${index + 1}. ${track.title}</strong><br /><span>${artist}</span>`;

  const duration = document.createElement("span");
  duration.textContent = track.duration || "--";

  const actionButton = document.createElement("button");
  actionButton.type = "button";
  actionButton.className = "track-action";
  actionButton.textContent = "Download";
  actionButton.addEventListener("click", () => {
    downloadTrack(index, track.title);
  });

  const meta = document.createElement("div");
  meta.className = "track-meta";
  meta.append(duration, actionButton);

  item.append(title, meta);
  return item;
};

const renderTracks = (tracks) => {
  trackList.innerHTML = "";
  if (!tracks.length) {
    trackList.innerHTML = '<li class="empty">No tracks were found for this playlist.</li>';
    return;
  }
  tracks.forEach((track, index) => {
    trackList.appendChild(buildTrackRow(track, index));
  });
};

const updateCover = (provider) => {
  playlistCover.style.background = provider.color;
  playlistCover.textContent = provider.icon;
};

const setStatus = (message, type = "info") => {
  statusMessage.textContent = message;
  statusMessage.dataset.type = type;
};

const setLoadingState = (isLoading) => {
  loadButton.disabled = isLoading;
  loadButton.textContent = isLoading ? "Loading…" : "Load playlist";
};

const setDownloadState = (isLoading, label = "Download all") => {
  downloadButton.disabled = isLoading;
  downloadButton.textContent = isLoading ? "Preparing zip…" : label;
};

const validateUrl = (value) => {
  if (!value) {
    return false;
  }

  return knownHosts.some((host) => value.toLowerCase().includes(host));
};

playlistForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const url = playlistUrlInput.value.trim();

  if (!validateUrl(url)) {
    playlistTitle.textContent = "Unsupported link";
    playlistMeta.textContent = "Please enter a Spotify, YouTube, or YouTube Music playlist URL.";
    trackList.innerHTML = '<li class="empty">We can only parse playlist links from supported providers.</li>';
    downloadButton.disabled = true;
    setStatus("Invalid playlist URL.", "error");
    return;
  }

  setLoadingState(true);
  setStatus("Fetching playlist metadata…", "info");

  try {
    const response = await fetch("/api/playlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Unable to load playlist.");
    }

    const provider = playlistProviders[data.provider] || playlistProviders.spotify;
    playlistTitle.textContent = data.title;
    playlistMeta.textContent = `${data.tracks.length} tracks • Ready to export`;
    updateCover(provider);
    renderTracks(data.tracks);
    downloadButton.disabled = false;
    activeUrl = url;
    setStatus("Playlist ready. Download when you’re ready.", "success");
  } catch (error) {
    playlistTitle.textContent = "Unable to load playlist";
    playlistMeta.textContent = "Please verify the playlist URL and backend configuration.";
    trackList.innerHTML = '<li class="empty">We could not fetch tracks for this playlist.</li>';
    downloadButton.disabled = true;
    setStatus(error.message, "error");
  } finally {
    setLoadingState(false);
  }
});

const downloadTrack = async (index, title) => {
  if (!activeUrl) {
    setStatus("Load a playlist first.", "error");
    return;
  }

  setStatus(`Downloading track ${index + 1}…`, "info");
  try {
    const response = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: activeUrl, index }),
    });

    if (!response.ok) {
      const data = await response.json();
      throw new Error(data.error || "Unable to download track.");
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    const safeTitle = title ? title.replace(/[^a-z0-9-_]+/gi, "_") : `track-${index + 1}`;
    anchor.download = `${safeTitle}.zip`;
    anchor.click();
    URL.revokeObjectURL(url);
    setStatus("Track download ready!", "success");
  } catch (error) {
    setStatus(error.message, "error");
  }
};

downloadButton.addEventListener("click", async () => {
  if (!activeUrl) {
    setStatus("Load a playlist first.", "error");
    return;
  }

  setDownloadState(true, "Download all");
  setStatus("Generating your zip download…", "info");

  try {
    const response = await fetch("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: activeUrl }),
    });

    if (!response.ok) {
      const data = await response.json();
      throw new Error(data.error || "Unable to generate zip.");
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "playlist.zip";
    anchor.click();
    URL.revokeObjectURL(url);
    setStatus("Download ready!", "success");
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    setDownloadState(false, "Download all");
  }
});
