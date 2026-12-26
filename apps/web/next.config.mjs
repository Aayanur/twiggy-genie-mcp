const hosted = process.env.TWIGGY_STATIC === "1";
export default {
  devIndicators: false,
  ...(hosted
    ? { output: "export", distDir: "out" }
    : {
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
      }),
};
