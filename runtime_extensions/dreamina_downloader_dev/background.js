chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === 'DOWNLOAD') {
      chrome.downloads.download({
          url: request.url,
          filename: request.filename || `dreamina_video_${Date.now()}.mp4`,
          saveAs: true // 让用户选择保存路径
      }, (downloadId) => {
          if (chrome.runtime.lastError) {
              console.error("Download error:", chrome.runtime.lastError.message);
          } else {
              console.log("Download started with ID:", downloadId);
          }
      });
  }
});
