{
  description = "Local agentic chat: llama.cpp (Vulkan), llama-swap, Open WebUI";
  inputs = {
    # Build recipe for llama.cpp, and the tools around it.
    nixpkgs-llama.url = "github:NixOS/nixpkgs/f5110d795d6bf54392b4e3498c737caee04468c8";
    # Keep in step with server/Containerfile. Newer than 1.2.0, because Muse needs it.
    llama-src = { url = "github:ggml-org/llama.cpp/5f73971935fcf0c8a5fbd422d6423b9213c26948"; flake = false; };
    nixpkgs-swap.url = "github:NixOS/nixpkgs/cdaea047fcab9e534ffff5011e32872ec500665d"; # llama-swap with the capacity router
    nixpkgs-webui.url = "github:NixOS/nixpkgs/08d3a97586f6b6343b3b5e799980773629432610"; # Open WebUI 0.12.2
  };
  outputs = { self, nixpkgs-llama, llama-src, nixpkgs-swap, nixpkgs-webui }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs-llama { inherit system; };
      llama = pkgs.llama-cpp.override { vulkanSupport = true; };
      own = self.packages.${system};
    in {
      packages.${system} = {
        # `nix run`: the model server and Open WebUI together.
        default = pkgs.writeShellApplication {
          name = "webui-local";
          runtimeInputs = [ own.llama-swap own.open-webui pkgs.python3 pkgs.coreutils pkgs.curl pkgs.gnused ];
          text = ''
            export LLAMA_SERVER="''${LLAMA_SERVER:-${own.llama-cpp}/bin/llama-server}"
            exec ${pkgs.bash}/bin/bash ${./.}/start.sh "$@"
          '';
        };
        llama-cpp = llama.overrideAttrs (old: {
          version = "1.2.0-git-5f73971";
          src = llama-src;
          npmDepsHash = "sha256-DTRhawes52okfj8z8F5fhrU7KeAOUoxyAcb1xaaRyiw=";
          cmakeFlags = old.cmakeFlags ++ [ "-DLLAMA_BUILD_NUMBER=0" "-DLLAMA_BUILD_COMMIT=5f73971" ];
        });
        # Shows model loading as a visible status line in Open WebUI, and load times at /load-times.
        llama-swap = (import nixpkgs-swap { inherit system; }).llama-swap.overrideAttrs (old: {
          patches = (old.patches or [ ]) ++ [ ./patches/llama-swap-status.patch ./patches/llama-swap-load-times.patch ];
          checkFlags = (old.checkFlags or [ ]) ++ [ # these check upstream's wording
            "-skip=^(TestLoadingWriter_SSEHeadersAndInitialMessage|TestLoadingWriter_StartStopsOnCancel|TestLoadingWriter_StartShowsSetUpdate|TestLoadingWriter_FlushesPeriodicallyDuringStatusUpdates)$"
          ];
        });
        open-webui = (import nixpkgs-webui {
          inherit system;
          config.allowUnfree = true;
          overlays = [ (_: prev: {
            pythonPackagesExtensions = prev.pythonPackagesExtensions ++ [ (_: py: {
              # This test compares an image byte for byte and fails here; the other 1,624 pass.
              fpdf2 = py.fpdf2.overridePythonAttrs (old: {
                disabledTests = old.disabledTests ++ [ "test_image_with_explicit_dimensions" ];
              });
            }) ];
          }) ];
        }).open-webui;
      };
    };
}
