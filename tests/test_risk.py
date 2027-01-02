import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, SCRIPTS)

import risk

# Mirrors policy/policy.json (test_shipped_policy_matches keeps the path rules and secret patterns in sync).
POLICY = {
    "size": {"medium_lines": 300, "high_lines": 1000, "medium_files": 10, "high_files": 30},
    "path_rules": [
        {"risk": "high", "reason": "CI or workflow file",
         "globs": [".github/**"]},
        {"risk": "high", "reason": "Git plumbing file",
         "globs": ["**/.gitmodules", "**/.gitattributes", "**/CODEOWNERS"]},
        {"risk": "high", "reason": "Infrastructure as code",
         "globs": ["**/*.tf", "**/*.tfvars", "**/*.tf.json", "**/*.hcl", "**/*.tofu", "**/*.tofu.json",
                   "**/*.tfvars.json", "**/*.tftpl", "**/serverless.y*ml", "**/cdk.json", "**/pulumi.y*ml",
                   "**/pulumi.*.y*ml", "**/*.bicep", "**/*.bicepparam", "**/samconfig.toml", "**/*.cfn.y*ml",
                   "**/cloudformation/**"]},
        {"risk": "high", "reason": "Auth, crypto, secrets, or IAM",
         "globs": ["**/auth/**", "**/*auth*", "**/*auth*/**", "**/crypto/**", "**/secrets/**", "**/*iam*",
                   "**/*iam*/**", "**/*kms*", "**/*kms*/**", "**/*security_group*", "**/*security_group*/**",
                   "**/crypto.*", "**/*encrypt*", "**/*decrypt*", "**/secrets.*", "**/credentials.*", "**/.env",
                   "**/.env.local", "**/.env.*.local", "**/.env.prod", "**/.env.production", "**/.env.staging", "**/.env.stage", "**/.env.stg", "**/.env.preprod", "**/.env.uat", "**/.env.qa", "**/.env.live", "**/.env.dev", "**/.env.development", "**/.env.test", "**/.env.testing", "**/.env.secret", "**/.env.secrets",
                   "**/*.key", "**/*.p12",
                   "**/*.pfx", "**/*.jks", "**/*.keystore", "**/*.ppk", "**/id_rsa", "**/id_ecdsa", "**/id_ed25519",
                   "**/.netrc", "**/.pypirc", "**/.pgpass", "**/.git-credentials", "**/.htpasswd", "**/kubeconfig",
                   "**/*.tfstate*"]},
        {"risk": "high", "reason": "Code that CI or dev tooling runs",
         "globs": ["**/Makefile", "**/GNUmakefile", "**/*.mk", "**/action.yml", "**/action.yaml", "**/conftest.py",
                   "**/setup.py", "**/setup.cfg", "**/tox.ini", "**/noxfile.py", "**/build.rs", "**/gradlew",
                   "**/gradle-wrapper.properties", "**/.npmrc", "**/.yarnrc", "**/.yarnrc.yml", "**/bunfig.toml",
                   "**/pip.conf", "**/uv.lock", "**/bun.lock", "**/bun.lockb", "**/composer.lock",
                   "**/.pre-commit-config.yaml", "**/.devcontainer/**", ".devcontainer.json", "**/.vscode/tasks.json",
                   "**/.claude/**", "**/.mcp.json", "**/.cursor/**", "**/.codex/**", "**/.gemini/**", "**/.agents/**",
                   "**/gradlew.bat", "**/gradle-wrapper.jar", "**/mvnw", "**/mvnw.cmd", "**/.mvn/**",
                   "**/.yarn/releases/**", "**/.yarn/plugins/**", "**/.pnpmfile.*", "**/.cargo/config",
                   "**/.cargo/config.toml", "**/.husky/**", "**/.githooks/**", "**/lefthook.y*ml", "**/.lefthook.y*ml",
                   "**/.envrc", "**/pytest.ini", "**/.gitleaks.toml", "**/.gitleaksignore", "**/.trivyignore*",
                   "**/trivy.yaml", "**/.checkov.y*ml", "**/zizmor.yml", "**/.cargo", "**/.yarn", "**/.vscode",
                   "**/renovate.json*", "**/.renovaterc*", "**/.pytest.ini", "**/pytest.toml", "**/.pytest.toml",
                   "**/tox.toml", "**/sitecustomize.py", "**/usercustomize.py", "**/.pylintrc", "**/pylintrc",
                   "**/.pnp.cjs", "**/.pnp.loader.mjs", "**/lefthook.toml", "**/lefthook.json", "**/lefthook-local.*",
                   "**/.lefthook.toml", "**/.lefthook.json", "**/.lefthook-local.*", "**/.lefthook/**",
                   "**/.lintstagedrc*", "**/lint-staged.config.*", "**/mise.toml", "**/mise.local.toml",
                   "**/.mise.toml", "**/.mise/**", "**/*.bazelrc", "**/flake.nix", "**/.vscode/mcp.json",
                   "**/.windsurf/**", "**/.kiro/**", "**/.roo/**", "**/.opencode/**", "**/opencode.json*",
                   "**/.goreleaser.y*ml", ".mergify.yml", "**/.secrets.baseline", "**/.semgrepignore", "**/.snyk",
                   "**/osv-scanner.toml", "**/.grype.y*ml"]},
        {"risk": "high", "reason": "Other CI system",
         "globs": ["**/Jenkinsfile*", ".circleci/**", ".buildkite/**", ".teamcity/**", ".gitlab-ci.yml", ".travis.yml",
                   "**/azure-pipelines*.y*ml", "bitbucket-pipelines.yml", ".drone.yml", ".woodpecker/**",
                   ".woodpecker.yml", "**/buildspec*.y*ml", "**/cloudbuild.y*ml", ".gitlab/ci/**", ".gitlab-ci/**",
                   "**/*.gitlab-ci.yml", ".gitea/**", ".forgejo/**", ".tekton/**", ".semaphore/**", "**/appveyor.yml",
                   "**/.appveyor.yml", ".cirrus.y*ml", ".cirrus.star"]},
        {"risk": "high", "reason": "Script that a workflow runs",
         "globs": ["ci/**", ".ci/**", "scripts/ci/**"]},
        {"risk": "high", "reason": "Compiled code the diff cannot show",
         "globs": ["**/*.jar", "**/*.war", "**/*.aar", "**/*.class", "**/*.pyc", "**/*.pyd", "**/*.pyz", "**/*.so",
                   "**/*.so.*", "**/*.dll", "**/*.exe", "**/*.dylib", "**/*.node", "**/*.wasm", "**/*.whl",
                   "**/*.msi"]},
        {"risk": "medium", "reason": "Dependency or build file",
         "globs": ["**/package-lock.json", "**/package.json", "**/yarn.lock", "**/pnpm-lock.yaml", "**/poetry.lock",
                   "**/pyproject.toml", "**/requirements*.txt", "**/Dockerfile*", "**/go.mod", "**/go.sum",
                   "**/Cargo.toml", "**/Cargo.lock", "**/Gemfile", "**/Gemfile.lock", "**/pom.xml", "**/*.gradle*",
                   "**/npm-shrinkwrap.json", "**/pnpm-workspace.y*ml", "**/Pipfile", "**/Pipfile.lock", "**/pdm.lock",
                   "**/requirements/*.txt", "**/requirements*.in", "**/constraints*.txt", "**/composer.json",
                   "**/*.versions.toml", "**/Directory.*.props", "**/Directory.*.targets", "**/nuget.config",
                   "**/packages.lock.json", "**/*.csproj", "**/*.Dockerfile", "**/Containerfile*",
                   "**/docker-compose*.y*ml", "**/compose*.y*ml", "**/.tool-versions", "**/WORKSPACE",
                   "**/WORKSPACE.bazel", "**/MODULE.bazel*", "**/BUILD.bazel", "**/*.bzl", "**/*.nix", "**/flake.lock",
                   "**/Vagrantfile", "**/.yarn/cache/**", "**/node_modules/**", "**/Makefile.*", "**/meson.build",
                   "**/*.cmake", "**/rust-toolchain*", "**/gradle.properties", "**/buildSrc/**", "**/*.sbt",
                   "**/mix.exs", "**/mix.lock", "**/Package.swift", "**/Package.resolved", "**/Podfile",
                   "**/Podfile.lock", "**/*.gemspec", "**/deno.json*", "**/deno.lock", "**/pylock*.toml",
                   "**/pixi.toml", "**/pixi.lock", "**/environment.y*ml", "**/pip.ini", "**/*.fsproj", "**/*.vbproj",
                   "**/*.vcxproj", "**/*.pth"]},
        {"risk": "medium", "reason": "Tool or agent configuration",
         "globs": ["**/jest.config.*", "**/vitest.config.*", "**/vite.config.*", "**/playwright.config.*",
                   "**/webpack.config.*", "**/rollup.config.*", "**/babel.config.*", "**/eslint.config.*",
                   "**/next.config.*", "**/postcss.config.*", "**/CMakeLists.txt", "**/.eslintrc*", "**/Rakefile",
                   "**/justfile", "**/gulpfile.*", "**/Gruntfile.*", "**/CLAUDE.md", "**/AGENTS.md", "**/GEMINI.md",
                   "**/.cursorrules", "**/mypy.ini", "**/.mypy.ini", "**/.flake8", "**/.prettierrc*", "**/.babelrc*",
                   "**/.mocharc*", "**/.justfile", "**/Taskfile*.y*ml", "**/.vscode/launch.json",
                   "**/.idea/runConfigurations/**", "**/.windsurfrules", "**/.clinerules", "**/.clinerules/**",
                   "**/CLAUDE.local.md"]},
        {"risk": "medium", "reason": "Deployment manifest",
         "globs": ["**/k8s/**/*.y*ml", "**/kubernetes/**/*.y*ml", "**/helm/**/*.y*ml", "**/helm/**/*.tpl",
                   "**/Chart.yaml", "**/kustomization.y*ml"]},
        {"risk": "medium", "reason": "Certificate or key file",
         "globs": ["**/*.pem"]},
    ],
    "deleted_test_risk": "high",
    "secret_patterns": [
        {"name": "AWS access key id", "regex": "(AKIA|ASIA)[0-9A-Z]{16}"},
        {"name": "private key block", "regex": "-----BEGIN [A-Z ]*PRIVATE KEY( BLOCK)?-----"},
        {"name": "provider token", "regex": "gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22}|sk-ant-[A-Za-z0-9_-]{20}|xox[abeprs]-[A-Za-z0-9-]{10}|ghs_(?:[A-Za-z0-9.-]{1,60}_)?eyJ[A-Za-z0-9_-]{10,500}\\.[A-Za-z0-9_.-]{10,}|gl(?:pat|dt|rt|cbt|ptt|soat|agent)-[A-Za-z0-9_-]{20}[A-Za-z0-9_.-]*|npm_[A-Za-z0-9]{36,}|pypi-AgE[A-Za-z0-9_-]{50,}|[sr]k_live_[A-Za-z0-9]{16,}|AIza[A-Za-z0-9_-]{35,}|sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]*|hf_[A-Za-z0-9]{34,}|hooks\\.slack\\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{20,}"},
        {"name": "generic token assignment", "regex": "(?i)(api[_-]?key|secret([_-]?(access[_-]?)?key)?|token|password)['\"]?\\s*[:=]\\s*['\"`][^'\"\\s]{12,}['\"`]"},
    ],
}

# Built at runtime so no secret-shaped literal sits in this file.
FAKE_KEY = "AKIA" + "Q" * 16


def classify(changes, added=(), deleted=None):
    return risk.classify(list(changes), list(added), POLICY, deleted)


class GlobTest(unittest.TestCase):
    def test_globs(self):
        cases = [
            ("main.tf", "**/*.tf", True),                 # **/x matches at the root
            ("a/b/main.tf", "**/*.tf", True),
            ("main.tfx", "**/*.tf", False),
            (".github/workflows/ci.yml", ".github/**", True),
            (".github", ".github/**", False),
            ("x/.github/ci.yml", ".github/**", False),    # anchored at the root
            ("auth/login.py", "**/auth/**", True),
            ("src/auth/a/b.py", "**/auth/**", True),
            ("src/author/b.py", "**/auth/**", False),
            ("a/b", "a/**/b", True),                      # ** is zero segments
            ("a/x/y/b", "a/**/b", True),
            ("ab", "a/**/b", False),
            ("src/app.py", "*.py", False),                # * does not cross /
            ("app.py", "*.py", True),
            ("Main.TF", "**/*.tf", False),                # match_glob itself is case-sensitive
            ("mainxtf", "**/*.tf", False),                # . is literal
            ("anything/at/all", "**", True),
        ]
        for path, pattern, want in cases:
            with self.subTest(path=path, pattern=pattern):
                self.assertIs(risk.match_glob(path, pattern), want)


class ClassifyTest(unittest.TestCase):
    def test_empty_diff_is_low(self):
        self.assertEqual(classify([]), {"risk": "low", "reasons": [], "files": 0, "lines": 0})

    def test_plain_change_is_low(self):
        r = classify([("M", "src/app.py")], [("src/app.py", 3, "x = 1")], {"src/app.py": 1})
        self.assertEqual((r["risk"], r["reasons"], r["files"], r["lines"]), ("low", [], 1, 2))
        # Root-only tooling rules do not reach look-alikes deeper in the tree.
        for path in ("src/ci/x.py", "docs/claude/notes.md", "docs/.devcontainer.json"):
            self.assertEqual(classify([("M", path)])["risk"], "low", path)

    def test_path_rules(self):
        cases = [
            (".github/workflows/ci.yml", "high", "CI or workflow file"),
            ("infra/main.tf", "high", "Infrastructure as code"),
            ("prod.tfvars", "high", "Infrastructure as code"),
            ("infra/x.tf.json", "high", "Infrastructure as code"),
            ("src/auth/login.py", "high", "Auth, crypto, secrets, or IAM"),
            ("crypto/aes.py", "high", "Auth, crypto, secrets, or IAM"),
            ("deploy/secrets/a.yaml", "high", "Auth, crypto, secrets, or IAM"),
            ("modules/iam_roles.py", "high", "Auth, crypto, secrets, or IAM"),
            ("kms.py", "high", "Auth, crypto, secrets, or IAM"),
            ("net/security_group_rules.py", "high", "Auth, crypto, secrets, or IAM"),
            ("package-lock.json", "medium", "Dependency or build file"),
            ("api/poetry.lock", "medium", "Dependency or build file"),
            ("requirements-dev.txt", "medium", "Dependency or build file"),
            ("docker/Dockerfile.prod", "medium", "Dependency or build file"),
            ("go.sum", "medium", "Dependency or build file"),
            # a. sensitive directory names, not only file names
            ("terraform/iam/roles.json", "high", "Auth, crypto, secrets, or IAM"),
            ("iam/policy.json", "high", "Auth, crypto, secrets, or IAM"),
            ("modules/security_group/rules.json", "high", "Auth, crypto, secrets, or IAM"),
            ("keys/kms_prod/key.json", "high", "Auth, crypto, secrets, or IAM"),
            ("services/authz/x.py", "high", "Auth, crypto, secrets, or IAM"),
            ("src/oauth_client.py", "high", "Auth, crypto, secrets, or IAM"),
            # b. path rules ignore case; the reason keeps the path as git reports it
            ("infra/IAM_roles.json", "high", "Auth, crypto, secrets, or IAM"),
            ("Auth/login.py", "high", "Auth, crypto, secrets, or IAM"),
            ("src/Kms.py", "high", "Auth, crypto, secrets, or IAM"),
            ("infra/MAIN.TF", "high", "Infrastructure as code"),
            ("dockerfile", "medium", "Dependency or build file"),
            # c. git plumbing
            (".gitmodules", "high", "Git plumbing file"),
            (".gitattributes", "high", "Git plumbing file"),
            ("sub/.gitattributes", "high", "Git plumbing file"),
            ("CODEOWNERS", "high", "Git plumbing file"),
            ("docs/CODEOWNERS", "high", "Git plumbing file"),
            # d. HCL
            ("live/prod/terragrunt.hcl", "high", "Infrastructure as code"),
            (".terraform.lock.hcl", "high", "Infrastructure as code"),
            # e. dependency and build files
            ("package.json", "medium", "Dependency or build file"),
            ("web/package.json", "medium", "Dependency or build file"),
            ("go.mod", "medium", "Dependency or build file"),
            ("svc/go.sum", "medium", "Dependency or build file"),
            ("Cargo.toml", "medium", "Dependency or build file"),
            ("crates/a/Cargo.lock", "medium", "Dependency or build file"),
            ("pyproject.toml", "medium", "Dependency or build file"),
            ("yarn.lock", "medium", "Dependency or build file"),
            ("pnpm-lock.yaml", "medium", "Dependency or build file"),
            ("Gemfile", "medium", "Dependency or build file"),
            ("Gemfile.lock", "medium", "Dependency or build file"),
            ("pom.xml", "medium", "Dependency or build file"),
            ("build.gradle", "medium", "Dependency or build file"),
            ("app/build.gradle.kts", "medium", "Dependency or build file"),
            ("settings.gradle", "medium", "Dependency or build file"),
            # f. code that CI or dev tooling runs, outside .github/
            ("Makefile", "high", "Code that CI or dev tooling runs"),
            ("sub/makefile", "high", "Code that CI or dev tooling runs"),
            ("action.yml", "high", "Code that CI or dev tooling runs"),
            ("action.yaml", "high", "Code that CI or dev tooling runs"),
            ("tools/act/action.yml", "high", "Code that CI or dev tooling runs"),  # uses: ./tools/act
            ("make/rules.mk", "high", "Code that CI or dev tooling runs"),
            ("crates/a/build.rs", "high", "Code that CI or dev tooling runs"),
            ("gradlew", "high", "Code that CI or dev tooling runs"),
            ("gradle/wrapper/gradle-wrapper.properties", "high", "Code that CI or dev tooling runs"),
            (".devcontainer.json", "high", "Code that CI or dev tooling runs"),
            (".yarnrc", "high", "Code that CI or dev tooling runs"),
            ("bunfig.toml", "high", "Code that CI or dev tooling runs"),
            (".pre-commit-config.yaml", "high", "Code that CI or dev tooling runs"),
            ("conftest.py", "high", "Code that CI or dev tooling runs"),
            ("pkg/conftest.py", "high", "Code that CI or dev tooling runs"),
            ("setup.py", "high", "Code that CI or dev tooling runs"),
            ("setup.cfg", "high", "Code that CI or dev tooling runs"),
            ("tox.ini", "high", "Code that CI or dev tooling runs"),
            ("noxfile.py", "high", "Code that CI or dev tooling runs"),
            (".devcontainer/devcontainer.json", "high", "Code that CI or dev tooling runs"),
            (".vscode/tasks.json", "high", "Code that CI or dev tooling runs"),
            (".claude/settings.json", "high", "Code that CI or dev tooling runs"),
            (".claude/hooks/pre.sh", "high", "Code that CI or dev tooling runs"),
            (".npmrc", "high", "Code that CI or dev tooling runs"),
            ("web/.yarnrc.yml", "high", "Code that CI or dev tooling runs"),
            ("pip.conf", "high", "Code that CI or dev tooling runs"),
            ("uv.lock", "high", "Code that CI or dev tooling runs"),
            ("web/bun.lock", "high", "Code that CI or dev tooling runs"),
            ("composer.lock", "high", "Code that CI or dev tooling runs"),
            # g. scripts that workflows call (edit this rule's globs to match your workflows)
            ("ci/build.sh", "high", "Script that a workflow runs"),
            (".ci/release.py", "high", "Script that a workflow runs"),
            ("scripts/ci/lint.sh", "high", "Script that a workflow runs"),
        ]
        for path, want, reason in cases:
            with self.subTest(path=path):
                r = classify([("M", path)])
                self.assertEqual(r["risk"], want)
                self.assertEqual(r["reasons"], [f"{reason}: {path}"])

    def test_codeowners_under_github_hits_both_rules(self):
        r = classify([("M", ".github/CODEOWNERS")])
        self.assertEqual(r["risk"], "high")
        self.assertEqual(r["reasons"], ["CI or workflow file: .github/CODEOWNERS",
                                        "Git plumbing file: .github/CODEOWNERS"])

    def test_shipped_policy_matches(self):
        with open(os.path.join(SCRIPTS, "..", "policy", "policy.json"), encoding="utf-8") as f:
            shipped = json.load(f)
        for key in ("path_rules", "secret_patterns"):
            self.assertEqual(shipped[key], POLICY[key])

    def test_equivalents_of_covered_files(self):
        cases = {
            "high": ["Jenkinsfile", ".circleci/config.yml", "azure-pipelines.yml", "pkg/a/.claude/settings.json", ".mcp.json",
                     ".husky/pre-commit", "gradle/wrapper/gradle-wrapper.jar", "mvnw", ".yarn/releases/y.cjs", "pytest.ini",
                     ".cargo/config.toml", "main.tofu", "prod.tfvars.json", "sub/.pre-commit-config.yaml", "renovate.json",
                     ".pytest.ini", "tox.toml", "sitecustomize.py", ".pylintrc", ".pnpmfile.cjs", ".pnpmfile.mjs", "lefthook.toml",
                     ".lintstagedrc.js", "mise.toml", ".vscode/mcp.json", ".gitlab/ci/build.yml", ".tekton/x.yaml",
                     ".gitea/workflows/x.yml", ".mergify.yml", "src/crypto.py", "src/encryption.py", "config/secrets.yaml",
                     "credentials.json", ".env", ".env.production", "app/.env.staging", ".env.development", "server.key", "id_rsa", "terraform.tfstate",
                     "serverless.yml", "Pulumi.yaml", "Pulumi.prod.yaml", "main.bicep", "user-data.tftpl", "lib/a.jar",
                     "native/x.so", "native/x.so.1", "web/a.wasm", "app.pyc"],
            "medium": ["Package.swift", "mix.lock", "deno.lock", "MODULE.bazel", "buildSrc/src/a.kt", ".prettierrc.js",
                       ".vscode/launch.json", "Taskfile.dist.yml", "k8s/deploy.yaml", "deploy/helm/templates/_x.tpl", "Chart.yaml",
                       "ca.pem", "npm-shrinkwrap.json", "Pipfile.lock", "requirements/prod.txt", "app.csproj", "api.Dockerfile",
                       "docker-compose.yml", "jest.config.js", "CLAUDE.md", "next.config.js", "CMakeLists.txt"],
            "low": ["docs/pipeline.md", "src/compose.py", "src/config.toml", "docs/claude.txt", ".vscode/settings.json",
                    ".env.example", "assets/secret.png", "docs/kubernetes/intro.md", "src/helm/client.py", "src/podfile_linker.rb",
                    "lib/tasks/lefthook.rake", ".gitlab/merge_request_templates/a.md"],
        }
        for want, paths in cases.items():
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(classify([("A", path)])["risk"], want)

    def test_symlink_at_a_protected_directory(self):
        for path in (".claude", ".devcontainer", "ci", ".github", "src/secrets", ".cargo", ".yarn", "a/.vscode"):
            with self.subTest(path=path):
                self.assertEqual(classify([("A", path)])["risk"], "high")
        self.assertEqual(classify([("A", "cicd")])["risk"], "low")

    def test_highest_floor_wins_and_reason_per_rule(self):
        r = classify([("M", "go.sum"), ("A", "a.tf"), ("A", "b.tf")])
        self.assertEqual(r["risk"], "high")
        self.assertEqual(r["reasons"], ["Infrastructure as code: a.tf (+1 more)",
                                        "Dependency or build file: go.sum"])

    def test_renamed_and_copied_paths_count(self):
        self.assertEqual(classify([("R", "docs/a.md"), ("R", ".github/a.md")])["risk"], "high")
        self.assertEqual(classify([("R", ".github/a.md"), ("R", "docs/a.md")])["risk"], "high")
        self.assertEqual(classify([("C", "infra/copy.tf")])["risk"], "high")

    def test_size_thresholds(self):
        def lines(n):
            return classify([("M", "a.py")], [("a.py", i, "x") for i in range(n)])

        self.assertEqual(lines(300)["risk"], "low")          # "over", not "at"
        self.assertEqual(lines(301)["risk"], "medium")
        self.assertEqual(lines(1000)["risk"], "medium")
        self.assertEqual(lines(1001)["risk"], "high")
        self.assertEqual(lines(1001)["reasons"], ["1001 lines changed (over 1000)"])
        # deleted lines count too
        r = classify([("M", "a.py")], [("a.py", 1, "x")], {"a.py": 200, "/dev/null": 100})
        self.assertEqual((r["risk"], r["lines"]), ("medium", 301))

        def files(n):
            return classify([("M", f"src/f{i}.py") for i in range(n)])

        self.assertEqual(files(10)["risk"], "low")
        self.assertEqual(files(11)["risk"], "medium")
        self.assertEqual(files(30)["risk"], "medium")
        self.assertEqual(files(31)["risk"], "high")
        self.assertEqual(files(31)["files"], 31)

    def test_deleted_tests(self):
        for path in ("tests/test_a.py", "test/a.js", "pkg/tests/data.json", "src/test_util.py",
                     "pkg/thing_test.go", "web/app.spec.ts", "src/foo.test.ts", "src/__tests__/a.js", "spec/foo_spec.rb",
                     "Tests/X.swift", "Foo.Tests/Bar.cs", "app/tests.py", "app/FooTest.java"):
            with self.subTest(path=path):
                r = classify([("D", path)])
                self.assertEqual(r["risk"], "high")
                self.assertEqual(r["reasons"], [f"deleted test file: {path}"])
        self.assertEqual(classify([("D", "src/app.py")])["risk"], "low")
        self.assertEqual(classify([("M", "tests/test_a.py")])["risk"], "low")
        for path in ("src/contest/a.py", "src/Latest.java", "src/latest.py", "docs/openapi_spec.yaml"):
            self.assertEqual(classify([("D", path)])["risk"], "low")

    def test_deleted_test_risk_comes_from_policy(self):
        policy = dict(POLICY, deleted_test_risk="medium")
        self.assertEqual(risk.classify([("D", "tests/test_a.py")], [], policy)["risk"], "medium")
        r = risk.classify([("M", "tests/test_a.py")], [], policy, {"tests/test_a.py": 1})
        self.assertEqual(r["risk"], "medium")

    def test_shrunk_tests(self):
        t = "tests/test_a.py"
        one = [(t, 1, "pass")]
        r = classify([("M", t)], one, {t: 2})                     # 1 added, 2 deleted
        self.assertEqual((r["risk"], r["reasons"]), ("high", [f"test file shrunk: {t}"]))
        r = classify([("M", t)], [], {t: 40})                     # emptied
        self.assertEqual(r["reasons"], [f"test file shrunk: {t}"])
        # renamed inside tests/ and gutted on the way
        r = classify([("R", "tests/test_old.py"), ("R", t)], [], {t: 5})
        self.assertEqual(r["reasons"], [f"test file shrunk: {t}"])
        self.assertEqual(classify([("M", t)], one, {t: 1})["risk"], "low")      # same size
        self.assertEqual(classify([("M", t)], one * 3, {t: 1})["risk"], "low")  # only grows
        self.assertEqual(classify([("M", t)], one)["risk"], "low")
        # deletions in another file, or in a non-test file, do not count
        self.assertEqual(classify([("M", t), ("M", "src/a.py")], one, {"src/a.py": 9})["risk"], "low")
        self.assertEqual(classify([("M", "src/a.py")], [], {"src/a.py": 9})["risk"], "low")
        # a deleted test is reported once, as deleted
        self.assertEqual(classify([("D", t)], [], {"/dev/null": 9})["reasons"],
                         [f"deleted test file: {t}"])

    def test_blank_or_commented_lines_do_not_replace_a_test(self):
        t = "tests/test_a.py"
        for filler in ("", "   ", "# assert x", "  // expect(x)"):
            with self.subTest(filler=filler):
                r = classify([("M", t)], [(t, i, filler) for i in range(1, 6)], {t: 5})
                self.assertEqual(r["reasons"], [f"test file shrunk: {t}"])
        # A line that looks like a comment can switch a test on, so removing one still counts.
        self.assertEqual(risk.classify([("M", t)], [], POLICY, {t: 5}, {t: 0})["risk"], "high")

    def test_is_code(self):
        for text, path, want in (("#[test]", "tests/a.rs", True), ("#[Test]", "tests/a.php", True), ("# x", "tests/a.php", False),
                                 ("#include <x>", "tests/a.c", True), ("#[x]", "tests/a.py", False), ("// x", "tests/a.rs", False)):
            with self.subTest(text=text, path=path):
                self.assertEqual(risk.is_code(text, path), want)

    def test_changed_and_undone_inside_the_pr(self):
        r = risk.classify([("M", "a.md")], [], POLICY, undone=[("M", "b.md"), ("A", ".github/workflows/x.yml")])
        self.assertEqual((r["risk"], r["reasons"]), ("high", ["changed and undone inside the PR: .github/workflows/x.yml"]))
        for undone, want in (([("M", "b.md")], "low"), ([("A", "tests/test_x.py")], "high"), ([("A", ".claude")], "high"),
                             ([("M", "vendor/lib"), ("G", "vendor/lib")], "high"), ([("M", "package.json")], "medium")):
            with self.subTest(undone=undone):
                self.assertEqual(risk.classify([("M", "a.md")], [], POLICY, undone=undone)["risk"], want)

    def test_binary_bytes_are_not_hidden_characters_or_lines(self):
        for name, data, want in (("a.PNG", b"\x89PNG \0\xc2\x85x\xcd\x8fx\xd8\x9c" + b"\r" * 400 + b"\xff", ("low", 1)),
                                 ("a.js", b"# ok \xc2\x85run: x", ("high", 1)), ("a.js", b"\xff // \xe2\x80\xa8run()", ("high", 1)),
                                 # Node runs this, so content never makes a file binary here.
                                 ("a.js", b"// \0\xff" + b"\rx()" * 1500, ("high", 1501)), ("a.js", b"// \0\xff\rx()", ("high", 2))):
            with self.subTest(data=data[:12]):
                r = risk.classify([("A", name)], [(name, 1, data.decode("utf-8", "surrogateescape"))], POLICY)
                self.assertEqual((r["risk"], r["lines"]), want)

    def test_bare_carriage_returns_count_as_lines(self):
        self.assertEqual(classify([("M", "a.py")], [("a.py", 1, "x\r" * 1500)])["risk"], "high")
        self.assertEqual(classify([("M", "a.py")], [("a.py", 1, "x\r")])["lines"], 1)  # CRLF file

    def test_a_bare_carriage_return_hides_code(self):
        for name, text, want in (("a.py", "# ok\rrun()", "high"), ("a.py", "# ok\r", "low"), ("a.py", "# ok\\rrun()", "low"),
                                 ("a.js.tmpl", "// ok\rrun()", "high"), ("a.txt", "10%\r20%\x0c", "low"), ("LICENSE", "\x0c", "low"),
                                 ("a.py", "\x0c", "low"), ("a.sql", "x\r\0", "low"), ("a.sql", "\0x\0\r\0", "low")):
            with self.subTest(name=name, text=text):
                r = classify([("M", name)], [(name, 1, text)])
                self.assertEqual((r["risk"], r["reasons"]), (want, [f"hidden Unicode control character in {name}:1"] if want == "high" else []))

    def test_line_ends_that_only_pip_knows(self):
        for name in ("requirements.txt", "app/constraints-dev.txt", "requirements.in"):
            for end in "\r\v\f\x1c\x85\udc85\0":
                with self.subTest(name=name, end=end):
                    self.assertIn(f"hidden Unicode control character in {name}:1",
                                  classify([("M", name)], [(name, 1, f"a==1 # ok{end}evil==1")])["reasons"])

    def test_a_page_break_is_not_hidden(self):
        for name, text in (("Makefile.in", "\x0c"), ("config.h.in", "a\x0cb"), ("CMakeLists.txt", "\x0c"), ("requirements.txt", "a==1\x0c\r")):
            with self.subTest(name=name):
                self.assertNotIn("hidden", " ".join(classify([("M", name)], [(name, 1, text)])["reasons"]))

    def test_hidden_unicode_is_high(self):
        for char in ("\u202e", "\u2066", "\U000e0041", "\u2028", "\u2029", "\u0085"):
            r = classify([("M", "a.js")], [("a.js", 3, f"x {char} y")])
            self.assertEqual((r["risk"], r["reasons"]), ("high", ["hidden Unicode control character in a.js:3"]))
        self.assertEqual(classify([("M", "a.md")], [("a.md", 1, "\u05e9\u05dc\u05d5\u05dd \U0001f468\u200d\U0001f469")])["risk"], "low")

    def test_invisible_characters_that_carry_data_or_change_a_name(self):
        for text in ("eval(d(`\ufe01\ufe0a\U000e0120`))", "x`\U000e0150`", "const {a,\u3164} = req.query", "if (admin\u200d == 1)",
                     "admin\u200c", "\u200b\u200c\u200b", "admin\u200d\u200d == 1", "admin\ufe0f", "admin\u034f", "a1\ufe0f", "a\u200d\ufe0f", "a\u200d\u034f",
                     "d(`\U000e0200`)", "d(`\U000e0080`)", "d(`\u206a`)", "d(`\ufe01\u200b\ufe02`)", "d(`\u034f\u180b\u034f`)", "d(`\u200e\u200f\u200e`)", "d(`\u061c\u200e\u061c`)", "d(`\u00ad\u200b\u00ad`)",
                     "a\u180b", "a\u17b4"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(classify([("M", "a.js")], [("a.js", 1, text)])["reasons"],
                                 ["hidden Unicode control character in a.js:1"])
        # Emoji, keycaps, Han variants, Persian, Hindi, a byte order mark, and what machine translation leaves behind.
        for text in ("\u2764\ufe0f ok", "1\ufe0f\u20e3", "\U0001f3f3\ufe0f\u200d\U0001f308", "\u845b\U000e0100", "\u0645\u06cc\u200c\u062e",
                     "\u0915\u094d\u200d\u0937", "\ufeffusing System;", "x \u200b\u200b y", "word\u200b", "x \u200b\u200b\u200b y", '"PDF\u061c"',
                     "#\ufe0f\u20e3", "\u2764\ufe0f\u200d\U0001f525", "\u2764\ufe0f\u200b\u200b x",
                     "\u0627\u200f \u200e(1)\u061c"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(classify([("M", "a.js")], [("a.js", 1, text)])["risk"], "low")

    def test_hidden_character_in_a_file_name(self):
        r = classify([("A", "src/a\u202egnp.js")])
        self.assertEqual((r["risk"], r["reasons"]),
                         ("high", ["hidden Unicode control character in the name of 'src/a\\u202egnp.js'"]))

    def test_path_rules_cover_the_names_that_a_symlink_gives(self):
        aliases = {"agent/settings.json": [".claude/settings.json"]}
        r = risk.classify([("M", "agent/settings.json")], [], POLICY, aliases=aliases)
        self.assertEqual((r["risk"], r["files"], r["reasons"]),
                         ("high", 1, ["Code that CI or dev tooling runs: agent/settings.json"]))
        undone = risk.classify([], [], POLICY, undone=[("M", "agent/settings.json")], aliases=aliases)
        self.assertEqual(undone["risk"], "high")

    def test_lfs_pointer_change_is_high(self):
        r = classify([("M", "a.bin")], [("a.bin", 2, "oid sha256:" + "a" * 64)])
        self.assertEqual((r["risk"], r["reasons"]), ("high", ["Git LFS pointer changed: a.bin"]))

    def test_secret_shapes(self):
        value = "v" * 20
        hits = [f'"password": "{value}"', f"'api_key': '{value}'", f'SECRET_KEY = "{value}"', f'AWS_SECRET_ACCESS_KEY="{value}"',
                f"token: `{value}`", 'password = "abc`defghijklmnop"', "ASIA" + "Q" * 16, "ghp_" + "a" * 36, "sk-ant-" + "a" * 20,
                "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----",
                "ghs_" + "123_eyJ" + "a" * 20 + "." + "b" * 20, "glpat-" + "a" * 20, "npm_" + "a" * 36, "pypi-" + "AgE" + "a" * 50,
                "sk_live_" + "a" * 16, "AIza" + "a" * 35, "sk-proj-" + "a" * 20, "hf_" + "a" * 34,
                "hooks.slack.com/services/" + "T0/B0/" + "a" * 20, "\0".join(FAKE_KEY)]
        for text in hits:
            with self.subTest(text=text):
                self.assertEqual(classify([("M", "a")], [("a", 1, text)])["reasons"], ["possible secret in a:1"])
        for text in ('"password": "short"', '"token_count": 1234567890123', "ghs_installation_token_for_the_repository_cache", '"secretName": "my-database-credentials"'):
            with self.subTest(text=text):
                self.assertEqual(classify([("M", "a")], [("a", 1, text)])["risk"], "low")

    def test_a_long_hostile_line_is_searched_in_time(self):
        start = time.monotonic()
        classify([("M", "a")], [("a", 1, "ghs_" + "eyJ" * 100000), ("a", 2, "ghs_eyJ" * 40000), ("a", 3, "a\u200d" * 50000 + "\u00e9")])
        self.assertLess(time.monotonic() - start, 10)

    def test_secret_hits_do_not_leak_the_value(self):
        token = "tok" + "9" * 20
        added = [
            ("src/a.py", 7, f"key = '{FAKE_KEY}'"),
            ("src/a.py", 9, "-----BEGIN RSA " + "PRIVATE KEY-----"),
            ("conf/app.yml", 2, f'password: "{token}"'),
            ("src/a.py", 10, "password = input()"),
        ]
        r = classify([("M", "src/a.py"), ("M", "conf/app.yml")], added)
        self.assertEqual(r["risk"], "high")
        self.assertEqual(r["reasons"], [
            "possible secret in src/a.py:7",
            "possible secret in src/a.py:9",
            "possible secret in conf/app.yml:2",
        ])
        out = json.dumps(r)
        self.assertNotIn(FAKE_KEY, out)
        self.assertNotIn(token, out)

    def test_unknown_risk_in_policy_raises(self):
        policy = dict(POLICY, path_rules=[{"risk": "none", "reason": "x", "globs": ["**"]}])
        with self.assertRaises(ValueError):
            risk.classify([("M", "a.py")], [], policy)


class ParseTest(unittest.TestCase):
    def test_name_status(self):
        out = "M\0a.py\0R100\0old.py\0new.py\0C75\0x.tf\0y.tf\0D\0gone.py\0"
        self.assertEqual(risk.parse_name_status(out), [
            ("M", "a.py"), ("r", "old.py"), ("R", "new.py"), ("C", "y.tf"), ("D", "gone.py")])
        self.assertEqual(risk.parse_name_status(""), [])

    def test_test_renamed_out_of_tests_is_a_deletion(self):
        self.assertEqual(risk.parse_name_status("R100\0tests/test_a.py\0attic/a.txt\0"),
                         [("d", "tests/test_a.py"), ("R", "attic/a.txt")])
        self.assertEqual(risk.parse_name_status("R090\0tests/test_a.py\0tests/test_b.py\0"),
                         [("r", "tests/test_a.py"), ("R", "tests/test_b.py")])

    def test_test_renamed_so_that_it_no_longer_runs(self):
        for old, new, gone in (("tests/test_a.py", "tests/a.py.bak", True), ("tests/test_a.py", "tests/helpers.py", True),
                               ("a_test.go", "a_test.go.bak", True), ("a.spec.ts", "a.spec.ts.txt", True),
                               ("tests/test_a.py", "tests/unit/test_a.py", False), ("a.test.js", "a.test.ts", False),
                               ("tests/data.json", "tests/data2.json", False), ("tests/f/a.yml", "tests/f/a.yaml", False),
                               ("src/test_a.py", "src/a.test.py", True), ("src/test_a.py", "src/Test_a.py", True),
                               ("p/a_test.go", "p/a.test.go", True), ("p/a_test.go", "p/a_spec.go", True),
                               ("spec/a_spec.rb", "spec/a_test.rb", True), ("a_test.py", "test_a.py", False),
                               ("src/test/java/FooTest.java", "src/main/java/FooTest.java", True),
                               ("src/test/java/FooTest.java", "src/test/java/BarTests.java", False),
                               ("a.spec.ts", "b.spec.tsx", False), ("a.spec.ts", "a.test.ts", True),
                               ("app/test_a.py", "app/tests.py", True), ("app/tests.py", "app/tests/test_a.py", False),
                               ("tests/test_a.py", "src/test_a.py", False)):
            with self.subTest(old=old, new=new):
                self.assertEqual(risk.parse_name_status(f"R100\0{old}\0{new}\0")[0], ("d" if gone else "r", old))

    def test_text_file_renamed_to_code(self):
        for old, new, want in (("a.txt", "a.html", "medium"), ("a.md", "a.mdx", "medium"), ("a.html", "a.js", "medium"), ("a.html", "a.mdx", "low"),
                               ("a.html", "a.txt", "low"), ("x.sh.disabled", "x.sh", "medium"), ("a.tmpl", "a.py", "medium"), ("a.png", "a.py", "medium"), ("a.png", "a.jpg", "low"),
                               ("a.pdf", "a.pdf.bak", "low"),
                               ("docs/sample.txt", "src/run.py", "medium"), ("a.sh.sample", "a.sh", "medium"), ("run.txt", "run", "medium"),
                               ("a.txt", "a.md", "low"), ("LICENSE.txt", "LICENSE", "low"), ("a.js", "a.tsx", "low"),
                               ("docs/run.py", "src/run.py", "low")):
            with self.subTest(old=old, new=new):
                r = classify(risk.parse_name_status(f"R090\0{old}\0{new}\0"))
                self.assertEqual((r["risk"], r["files"]), (want, 1))
                self.assertEqual(r["reasons"], [f"text or binary file under a name of another type: {new}"] if want == "medium" else [])

    def test_raw_records_and_submodule_pointers(self):
        out = (":100644 100644 aaa bbb M\0a.py\0"
               ":160000 160000 ccc ddd M\0vendor/lib\0"
               ":000000 160000 000 eee A\0new/sub\0"
               ":100644 100644 fff fff R100\0old.py\0new.py\0")
        self.assertEqual(risk.parse_name_status(out), [
            ("M", "a.py"), ("M", "vendor/lib"), ("G", "vendor/lib"), ("A", "new/sub"), ("G", "new/sub"),
            ("r", "old.py"), ("R", "new.py")])
        r = classify(risk.parse_name_status(out), [])
        self.assertEqual((r["risk"], r["files"]), ("high", 4))
        self.assertEqual(r["reasons"], ["submodule pointer changed: vendor/lib", "submodule pointer changed: new/sub"])

    def test_rename_counts_as_one_file_and_keeps_both_paths_for_rules(self):
        out = "".join(f"R100\0docs/a{i}.md\0docs/b{i}.md\0" for i in range(6))
        r = classify(risk.parse_name_status(out), [])
        self.assertEqual((r["risk"], r["files"]), ("low", 6))
        r = classify(risk.parse_name_status("R100\0.github/workflows/ci.yml\0docs/ci.yml\0"), [])
        self.assertEqual((r["risk"], r["files"]), ("high", 1))
        r = classify(risk.parse_name_status("R100\0tests/test_a.py\0attic/a.txt\0"), [])
        self.assertEqual((r["risk"], r["reasons"]), ("high", ["deleted test file: tests/test_a.py"]))

    def test_test_replaced_by_symlink_is_a_deletion(self):
        r = classify(risk.parse_name_status(":100644 120000 aaa bbb T\0tests/test_a.py\0"), [], {"tests/test_a.py": 40})
        self.assertEqual((r["risk"], r["reasons"]), ("high", ["deleted test file: tests/test_a.py"]))

    def test_name_status_errors(self):
        for bad in ("X\0a.py\0", "M\0", "R100\0only-one\0"):
            with self.subTest(bad=bad), self.assertRaises((ValueError, IndexError)):
                risk.parse_name_status(bad)

    def test_patch(self):
        out = (
            "diff --git a/a.py b/a.py\n"
            "index 111..222 100644\n"
            "--- a/a.py\n"
            "+++ b/a.py\n"
            "@@ -3,2 +3 @@ def f():\n"
            "-old one\n"
            "-old two\n"
            "+new\n"
            "@@ -9,0 +9,2 @@\n"
            "+++ b/not-a-header\n"       # added line whose text starts with "++ "
            "+last\n"
            "\\ No newline at end of file\n"
            "diff --git a/gone.py b/gone.py\n"
            "--- a/gone.py\n"
            "+++ /dev/null\n"
            "@@ -1 +0,0 @@\n"
            "-bye\n"
        )
        added, deleted, code = risk.parse_patch(out)
        self.assertEqual(added, [("a.py", 3, "new"), ("a.py", 9, "++ b/not-a-header"),
                                 ("a.py", 10, "last")])
        self.assertEqual(deleted, {"a.py": 2, "/dev/null": 1})
        self.assertEqual(code, deleted)
        self.assertEqual(risk.parse_patch(""), ([], {}, {}))
        self.assertEqual(risk.parse_patch("+++ b/a\n@@ -1,3 +0,0 @@\n-x\n-\n-# y\n")[1:], ({"a": 3}, {"a": 1}))

    def test_unquote_git(self):
        cases = [
            ("tests/test_a.py", "tests/test_a.py"),                    # plain
            ('"b/tests/test_a\\"b.py"', 'b/tests/test_a"b.py'),
            ('"a\\\\b\\tc"', "a\\b\tc"),
            ('"infra/\\303\\251t\\303\\251.tf"', "infra/été.tf"),      # octal UTF-8 bytes
            ('"infra/été\\"x.tf"', 'infra/été"x.tf'),                  # raw non-ASCII inside quotes
            ('"\\1341"', "\\1"),                                       # \134 is a backslash, not an escape
            ('a"b', 'a"b'),                                            # not wrapped: unchanged
            ('"open', '"open'),
            ('"', '"'),
            ("a\\303b", "a\\303b"),
        ]
        for s, want in cases:
            with self.subTest(s=s):
                self.assertEqual(risk.unquote_git(s), want)
        with self.assertRaises(KeyError):
            risk.unquote_git('"a\\qb"')

    def test_quoted_test_path_shrunk(self):
        path = 'tests/test_a"b.py'
        out = (
            'diff --git "a/tests/test_a\\"b.py" "b/tests/test_a\\"b.py"\n'
            '--- "a/tests/test_a\\"b.py"\n'
            '+++ "b/tests/test_a\\"b.py"\n'
            "@@ -2,2 +1,0 @@\n"
            "-one\n"
            "-two\n"
        )
        added, deleted, _ = risk.parse_patch(out)
        self.assertEqual((added, deleted), ([], {path: 2}))
        r = classify(risk.parse_name_status(f"M\0{path}\0"), added, deleted)
        self.assertEqual((r["risk"], r["reasons"]), ("high", [f"test file shrunk: {path}"]))

    def test_patch_errors(self):
        with self.assertRaises(ValueError):
            risk.parse_patch("+++ b/a\n@@ -0,0 +1,2 @@\n+one\n")        # truncated
        with self.assertRaises(ValueError):
            risk.parse_patch("+++ b/a\n@@ -0,0 +1,2 @@\n+one\n context\n")


@unittest.skipUnless(shutil.which("git"), "git not installed")
class CliTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.policy = os.path.join(self.dir, "policy.json")
        self.repo = os.path.join(self.dir, "repo")
        os.mkdir(self.repo)
        with open(self.policy, "w", encoding="utf-8") as f:
            json.dump(POLICY, f)
        self.git("init", "-q")
        self.write("src/app.py", "a\nb\nc\n")
        self.write("tests/test_app.py", "t\n")
        self.base = self.commit()

    def git(self, *args):
        cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
               "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args]
        return subprocess.run(cmd, cwd=self.repo, check=True, capture_output=True, text=True).stdout

    def write(self, path, text):
        full = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "c")
        return self.git("rev-parse", "HEAD").strip()

    def run_cli(self, base, head):
        return subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "risk.py"), "--policy", self.policy,
             f"--base={base}", f"--head={head}"],
            cwd=self.repo, capture_output=True, text=True, check=False)

    def test_end_to_end(self):
        self.write("src/app.py", "a\nB\nc\nkey = '" + FAKE_KEY + "'\n")
        self.write("infra/été.tf", "x\n")                 # non-ASCII path must still match
        self.write(".gitattributes", "* -diff\n")         # must not hide lines from the scan
        os.remove(os.path.join(self.repo, "tests", "test_app.py"))
        head = self.commit()

        p = self.run_cli(self.base, head)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn(FAKE_KEY, p.stdout + p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual(r["risk"], "high")
        self.assertEqual(r["files"], 4)
        self.assertEqual(r["lines"], 6)                   # 4 added + 2 deleted
        self.assertEqual(sorted(r["reasons"]), sorted([
            "Git plumbing file: .gitattributes",
            "Infrastructure as code: infra/été.tf",
            "deleted test file: tests/test_app.py",
            "possible secret in src/app.py:4",
        ]))

    def test_shrunk_test_end_to_end(self):
        self.write("tests/test_app.py", "t\n1\n2\n3\n")
        grown = self.commit()
        self.assertEqual(json.loads(self.run_cli(self.base, grown).stdout)["risk"], "low")
        self.write("tests/test_app.py", "x\n")
        r = json.loads(self.run_cli(grown, self.commit()).stdout)
        self.assertEqual((r["risk"], r["lines"]), ("high", 5))
        self.assertEqual(r["reasons"], ["test file shrunk: tests/test_app.py"])

    def test_undone_change_is_seen_but_a_merge_of_the_base_is_not(self):
        self.write(".github/workflows/x.yml", "on: push\n")
        self.commit()
        os.remove(os.path.join(self.repo, ".github", "workflows", "x.yml"))
        self.write("n.md", "n\n")
        r = json.loads(self.run_cli(self.base, self.commit()).stdout)
        self.assertEqual((r["risk"], r["files"]), ("high", 1))
        self.assertEqual(r["reasons"], ["changed and undone inside the PR: .github/workflows/x.yml"])
        # "Update branch" after the default branch changed a workflow: nothing of that is the PR's.
        self.git("checkout", "-q", "-b", "trunk", self.base)
        self.write(".github/workflows/y.yml", "on: push\n")
        trunk = self.commit()
        self.git("checkout", "-q", "-b", "pr", self.base)
        self.write("n.md", "n\n")
        self.commit()
        self.git("merge", "-q", "--no-verify", "-m", "m", trunk)
        r = json.loads(self.run_cli(trunk, self.git("rev-parse", "HEAD").strip()).stdout)
        self.assertEqual((r["risk"], r["reasons"]), ("low", []))

    def test_a_branch_reused_after_a_squash_merge_undoes_nothing(self):
        self.write(".github/workflows/x.yml", "on: push\n")
        old = self.commit()
        self.git("checkout", "-q", "-b", "trunk", self.base)
        self.write(".github/workflows/x.yml", "on: push\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "squash")
        trunk = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "--detach", old)
        self.git("merge", "-q", "--no-verify", "-m", "m", trunk)
        self.write("n.md", "n\n")
        r = json.loads(self.run_cli(trunk, self.commit()).stdout)
        self.assertEqual((r["risk"], r["reasons"], r["files"]), ("low", [], 1))

    def test_a_change_undone_by_a_merge_is_seen(self):
        # The change sits on a commit that forks off before the tip; one merge brings it in and the next drops it.
        self.write(".github/workflows/x.yml", "on: push\n")
        side = self.commit()
        self.git("checkout", "-q", "-b", "trunk", self.base)
        self.write("t.md", "t\n")
        trunk = self.commit()
        self.git("checkout", "-q", "--detach", side)
        self.git("merge", "-q", "--no-verify", "-m", "in", trunk)
        merged = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "--detach", trunk)
        self.write("n.md", "n\n")
        self.commit()
        self.git("merge", "-q", "--no-verify", "-s", "ours", "-m", "out", merged)
        r = json.loads(self.run_cli(trunk, self.git("rev-parse", "HEAD").strip()).stdout)
        self.assertEqual(r["reasons"], ["changed and undone inside the PR: .github/workflows/x.yml"])

    def test_renamed_shrunk_test_with_renames_off(self):
        self.write("tests/test_big.py", "".join(f"{i}\n" for i in range(20)))
        base = self.commit()
        self.git("config", "diff.renames", "false")
        os.remove(os.path.join(self.repo, "tests", "test_big.py"))
        self.write("tests/test_big2.py", "".join(f"{i}\n" for i in range(19)))
        r = json.loads(self.run_cli(base, self.commit()).stdout)
        self.assertEqual(r["risk"], "high")
        self.assertIn("test file shrunk: tests/test_big2.py", r["reasons"])

    @unittest.skipUnless(os.name == "posix", "filenames with invalid UTF-8 bytes need a POSIX filesystem")
    def test_paths_differing_by_invalid_utf8_stay_distinct(self):
        for b in range(0xF5, 0x100):  # 11 bytes that are never valid in UTF-8
            with open(os.path.join(os.fsencode(self.repo), b"a" + bytes([b]) + b".md"), "wb") as f:
                f.write(b"x\n")
        p = self.run_cli(self.base, self.commit())
        self.assertEqual(p.returncode, 0, p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual((r["risk"], r["files"], r["lines"]), ("medium", 11, 11))

    def test_empty_diff_is_low(self):
        p = self.run_cli(self.base, self.base)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), {"risk": "low", "reasons": [], "files": 0, "lines": 0})

    def test_submodule_pointer_bump_is_high(self):
        # Any commit id works as a gitlink target; no submodule checkout is needed.
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},vendor/lib")
        self.git("commit", "-q", "--no-verify", "-m", "sub")
        head = self.git("rev-parse", "HEAD").strip()
        p = self.run_cli(self.base, head)
        self.assertEqual(p.returncode, 0, p.stderr)
        r = json.loads(p.stdout)
        self.assertEqual((r["risk"], r["reasons"]), ("high", ["submodule pointer changed: vendor/lib"]))

    def link(self, name, target):
        sha = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.repo, input=target.encode(), check=True,
                             capture_output=True).stdout.decode().strip()
        self.git("update-index", "--add", "--cacheinfo", f"120000,{sha},{name}")

    def test_an_edit_behind_a_symlink_is_rated_under_both_names(self):
        for name, target in ((".claude", "agent"), ("docs/up", "../../outside"), ("docs/abs", "/etc"), ("web/.husky", "../hooks/")):
            self.link(name, target)
        self.git("commit", "-q", "--no-verify", "-m", "links")
        base = self.git("rev-parse", "HEAD").strip()
        for path, want in (("agent/settings.json", "high"), ("hooks/pre-commit", "high"), ("agents/x.json", "low"), ("outside/x", "low")):
            with self.subTest(path=path):
                self.write(path, "x\n")
                self.git("add", path)  # not -A: the links are not in the working tree
                self.git("commit", "-q", "--no-verify", "-m", "c")
                head = self.git("rev-parse", "HEAD").strip()
                r = json.loads(self.run_cli(base, head).stdout)
                self.assertEqual((r["risk"], r["files"]), (want, 1))
                base = head

    def test_a_new_or_moved_symlink_is_rated_by_what_it_brings_in(self):
        for path in ("tools/ci/deploy.sh", "notes/run.txt", "docs/a.md", "w.old/x.md", "deep/.claude/settings.json"):
            self.write(path, "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "files")
        base = self.git("rev-parse", "HEAD").strip()
        for name, target, want in (("scripts", "tools", "high"), ("run.py", "notes/run.txt", "medium"), ("README", "docs/a.md", "low"),
                                   ("x", "docs", "low"), ("y", "deep", "high"), ("gone", "nowhere", "low"), ("gone.py", "gone.txt", "medium"), ("w.d", "w.old", "low"),
                                   ("out", "../repo/tools", "high"), ("abs", "/srv", "high"), ("up", "..", "high"), ("self", "self", "low")):
            with self.subTest(name=name):
                self.link(name, target)
                self.git("commit", "-q", "--no-verify", "-m", "link")
                head = self.git("rev-parse", "HEAD").strip()
                r = json.loads(self.run_cli(base, head).stdout)
                self.assertEqual((r["risk"], r["files"]), (want, 1), r)
                base = head

    def test_a_symlink_changed_and_restored_is_high(self):
        self.link("dl", "docs")
        self.git("commit", "-q", "--no-verify", "-m", "a")
        base = self.git("rev-parse", "HEAD").strip()
        for target in ("/etc", "docs"):
            self.link("dl", target)
            self.git("commit", "-q", "--no-verify", "-m", target)
        r = json.loads(self.run_cli(base, self.git("rev-parse", "HEAD").strip()).stdout)
        self.assertEqual((r["risk"], r["files"], set(r["reasons"])), ("high", 0, {"changed and undone inside the PR: dl"}))

    def test_a_symlink_to_the_root_names_every_file(self):
        self.link(".claude", ".")
        self.git("commit", "-q", "--no-verify", "-m", "link")
        base = self.git("rev-parse", "HEAD").strip()
        self.write("settings.json", "x\n")
        self.git("add", "settings.json")
        self.git("commit", "-q", "--no-verify", "-m", "c")
        self.assertEqual(json.loads(self.run_cli(base, self.git("rev-parse", "HEAD").strip()).stdout)["risk"], "high")

    def test_ignored_submodule_is_still_seen(self):
        # A .gitmodules `ignore = all` hides the pointer from a plain `git diff`.
        self.write(".gitmodules", '[submodule "lib"]\n\tpath = vendor/lib\n\turl = https://example.invalid/x\n\tignore = all\n')
        # No `add -A` from here: the gitlink has no working-tree directory, so it would be staged as deleted.
        self.git("add", ".gitmodules")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.base},vendor/lib")
        self.git("commit", "-q", "--no-verify", "-m", "sub")
        base = self.git("rev-parse", "HEAD").strip()
        self.write("README.md", "x\n")
        self.git("add", "README.md")
        self.git("update-index", "--cacheinfo", f"160000,{base},vendor/lib")
        self.git("commit", "-q", "--no-verify", "-m", "bump")
        r = json.loads(self.run_cli(base, self.git("rev-parse", "HEAD").strip()).stdout)
        self.assertEqual((r["risk"], r["files"]), ("high", 2))
        self.assertIn("submodule pointer changed: vendor/lib", r["reasons"])

    def test_errors_exit_1(self):
        for base, head in (("0" * 40, self.base), ("--output=x", self.base)):
            with self.subTest(base=base):
                p = self.run_cli(base, head)
                self.assertEqual(p.returncode, 1)
                self.assertEqual(p.stdout, "")
                self.assertTrue(p.stderr.startswith("risk.py: "))
        self.policy = os.path.join(self.dir, "missing.json")
        self.assertEqual(self.run_cli(self.base, self.base).returncode, 1)


if __name__ == "__main__":
    unittest.main()
