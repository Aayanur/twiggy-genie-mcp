export default {
  devIndicators: false,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8000/api/:path*",
      },
      {
        source: "/genie/:path*",
        destination: "http://127.0.0.1:8001/genie/:path*",
      },
    ];
  },
};
