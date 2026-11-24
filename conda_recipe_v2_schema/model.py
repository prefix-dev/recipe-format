from __future__ import annotations

import json
import sys
from typing import Annotated, Any, ClassVar, Generic, Literal, TypeVar, Union

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    conint,
    constr,
)

SCHEMA_DRAFT = "http://json-schema.org/draft-07/schema#"
SCHEMA_URI = (
    "https://raw.githubusercontent.com/prefix-dev/recipe-format/refs/heads/main/schema.json"
)
SCHEMA_HTML = "https://github.com/prefix-dev/recipe-format"

SCHEMA_HEADER = {
    "$id": SCHEMA_URI,
    "$schema": SCHEMA_DRAFT,
    "title": "conda recipe file",
}


NonEmptyStr = constr(min_length=1)
PathNoBackslash = constr(pattern=r"^[^\\]+$")
UnsignedInt = conint(ge=0)
GitUrl = constr(pattern=r"((git|ssh|http(s)?)|(git@[\w\.]+))(:(\/\/)?)([\w\.@:\/\\-~]+)")
JinjaExpr = constr(pattern=r"\$\{\{[\s\S]*\}\}")


class StrictBaseModel(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


###########################
# Conditional formatting  #
###########################

T = TypeVar("T")
ConditionalList = Union[T, "IfStatement[T]", list[Union[T, "IfStatement[T]"]]]


class IfStatement(StrictBaseModel, Generic[T]):
    expr: str = Field(..., alias="if")
    then: T | list[T]
    otherwise: T | list[T] | None = Field(None, alias="else")


###################
# Glob section    #
###################

SingleGlob = NonEmptyStr

GlobVec = ConditionalList[SingleGlob]


class GlobDict(StrictBaseModel):
    include: GlobVec = Field([], description="Glob patterns to include")
    exclude: GlobVec = Field([], description="Glob patterns to exclude")


Glob = SingleGlob | GlobVec | GlobDict

####################
# Package section  #
####################


class SimplePackage(StrictBaseModel):
    name: str = Field(description="The package name")
    version: str = Field(description="The package version")


class ComplexPackage(StrictBaseModel):
    name: str | None = Field(
        None,
        description="The recipe name, this is only used to identify the name of the recipe.",
    )
    version: str | None = Field(
        None, description="The version of each output, this can be overwritten per output"
    )


###################
# Source section  #
###################

MD5Str = constr(min_length=32, max_length=32, pattern=r"[a-fA-F0-9]{32}") | JinjaExpr
SHA256Str = constr(min_length=64, max_length=64, pattern=r"[a-fA-F0-9]{64}") | JinjaExpr


# We will use a type for patches that doesn't allow standalone if statements so they must be inside a list
PatchesList = Union[PathNoBackslash, list[Union[PathNoBackslash, "IfStatement[PathNoBackslash]"]]]


class BaseSource(StrictBaseModel):
    patches: PatchesList = Field(
        [], description="A list of patches to apply after fetching the source"
    )
    target_directory: NonEmptyStr | None = Field(
        None, description="The location in the working directory to place the source"
    )
    filter: Glob = Field(
        None,
        description="Glob patterns to include or exclude files from the extracted source.",
    )


class DetailedPublisher(StrictBaseModel):
    github: NonEmptyStr | None = Field(
        None, description="`owner/repo` on GitHub. Exactly one of `github` or `gitlab` must be set."
    )
    gitlab: NonEmptyStr | None = Field(
        None, description="`owner/repo` on GitLab. Exactly one of `github` or `gitlab` must be set."
    )
    ref: NonEmptyStr | None = Field(
        None,
        description="Git ref the signing workflow must have run on (e.g. `refs/tags/v1.0`).",
    )
    repository_id: UnsignedInt | NonEmptyStr | None = Field(
        None, description="Immutable numeric ID of the repository."
    )
    owner_id: UnsignedInt | NonEmptyStr | None = Field(
        None, description="Immutable numeric ID of the repository owner (user or organization)."
    )
    environment: NonEmptyStr | None = Field(
        None, description="Deployment environment the signing workflow ran in (e.g. `release`)."
    )


Publisher = NonEmptyStr | DetailedPublisher


class AttestationConfig(StrictBaseModel):
    bundle_url: NonEmptyStr | None = Field(
        default=None,
        description="URL to download the attestation bundle from (e.g. a `.sigstore.json` file). Discovered automatically for PyPI sources and GitHub release assets if not specified.",
    )
    publishers: list[Publisher] = Field(
        default=[],
        description="Publisher identities to verify, either as a string (`github:owner/repo`, `github:owner(id)/repo(id)@refs/tags/v1.0`) or as a mapping. All specified publishers must match.",
    )


class UrlSource(BaseSource):
    url: NonEmptyStr | list[NonEmptyStr] = Field(
        ...,
        description="Url pointing to the source tar.gz|zip|tar.bz2|... (this can be a list of mirrors that point to the same file)",
    )
    sha256: SHA256Str | None = Field(None, description="The SHA256 hash of the source archive")
    md5: MD5Str | None = Field(None, description="The MD5 hash of the source archive")
    file_name: NonEmptyStr | None = Field(
        None,
        description="A file name to rename the downloaded file to (does not apply to archives).",
    )
    attestations: (
        AttestationConfig | Annotated[list[AttestationConfig], Field(min_length=1)] | None
    ) = Field(
        default=None,
        description="Sigstore attestations to verify for the downloaded source. Either one attestation or a list of attestations that must all verify.",
    )


class BaseGitSource(BaseSource):
    git: GitUrl | JinjaExpr = Field(..., description="The url that points to the git repository.")
    depth: UnsignedInt | None = Field(
        None, description="A value to use when shallow cloning the repository."
    )
    lfs: bool = Field(default=False, description="Should we LFS files be checked out as well")
    submodules: bool | None = Field(
        default=None,
        description="Whether to recursively initialize and update submodules.",
    )
    expected_commit: NonEmptyStr | None = Field(
        default=None,
        description="An expected commit hash to verify after checkout.",
    )


class GitRev(BaseGitSource):
    rev: NonEmptyStr = Field(..., description="Revision to checkout to (hash or ref)")


class GitTag(BaseGitSource):
    tag: NonEmptyStr = Field(..., description="Tag to checkout")


class GitBranch(BaseGitSource):
    branch: NonEmptyStr = Field(..., description="Branch to check out")


GitSource = GitRev | GitTag | GitBranch | BaseGitSource


class LocalSource(BaseSource):
    path: str = Field(..., description="A path on the local machine that contains the source.")
    sha256: SHA256Str | None = Field(None, description="The SHA256 hash of the source archive")
    md5: MD5Str | None = Field(None, description="The MD5 hash of the source archive")
    use_gitignore: bool = Field(
        default=True,
        description="Whether or not to use the .gitignore file when copying the source.",
    )
    file_name: NonEmptyStr | None = Field(
        None,
        description="A file name to rename the file to (does not apply to archives).",
    )


Source = UrlSource | GitSource | LocalSource

###################
# Build section   #
###################

PythonEntryPoint = str
MatchSpec = str


class RunExports(StrictBaseModel):
    weak: ConditionalList[MatchSpec] | None = Field(
        None, description="Weak run exports apply from the host env to the run env"
    )
    strong: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Strong run exports apply from the build and host env to the run env",
    )
    noarch: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Noarch run exports are the only ones looked at when building noarch packages",
    )
    weak_constraints: ConditionalList[MatchSpec] | None = Field(
        None, description="Weak run constraints add run_constraints from the host env"
    )
    strong_constraints: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Strong run constraints add run_constraints from the build and host env",
    )


class PostProcess(StrictBaseModel):
    files: ConditionalList[NonEmptyStr] = Field(
        ..., description="Files to apply post-processing to"
    )
    regex: str | JinjaExpr = Field(..., description="Regular expression pattern to match")
    replacement: str | JinjaExpr = Field(..., description="Replacement string")


class Build(StrictBaseModel):
    number: UnsignedInt | JinjaExpr | None = Field(
        0,
        description="Build number to version current build in addition to package version",
    )
    string: str | JinjaExpr | None = Field(
        None,
        description="The build string to identify build variant. This is usually omitted (can use `${{ hash }}`) variable here)",
    )
    skip: str | bool | list[str | bool] | None = Field(
        None,
        description="List of conditions under which to skip the build of the package. If any of these condition returns true the build is skipped.",
    )
    noarch: Literal["generic", "python"] | None = Field(
        None,
        description="Can be either 'generic' or 'python'. A noarch 'python' package compiles .pyc files upon installation.",
    )
    flags: ConditionalList[NonEmptyStr] | None = Field(
        None,
        description="Package variant flags (repodata v3, beta). Written into the `flags` array of `index.json`.",
    )

    script: str | Script | ConditionalList[NonEmptyStr] | None = Field(
        None,
        description="The script to execute to invoke the build. If the string is a single line and ends with `.sh` or `.bat`, then we interpret it as a file. Mutually exclusive with `steps`.",
    )
    steps: list[Step] | None = Field(
        None,
        description="Explicit build steps (experimental, alternative to `script`). Each step runs in its own scope. Mutually exclusive with `script`; an empty list disables default `build.sh`/`build.bat` discovery.",
    )

    merge_build_and_host_envs: bool | JinjaExpr | None = Field(
        default=False,
        description="Merge the build and host environments (used in many R packages on Windows)",
    )

    always_include_files: ConditionalList[NonEmptyStr] = Field(
        [],
        description="Files to be included even if they are present in the PREFIX before building.",
    )
    always_copy_files: ConditionalList[Glob] = Field(
        [],
        description="Do not soft- or hard-link these files but instead always copy them into the environment",
    )
    variant: Variant | None = Field(
        None, description="Options that influence how the different variants are computed."
    )
    python: Python | None = Field(None, description="Python specific build configuration")
    dynamic_linking: DynamicLinking | None = Field(
        None,
        description="Configuration to post-process dynamically linked libraries and executables",
    )

    prefix_detection: PrefixDetection | None = Field(
        None,
        description="Options that influence how the prefix replacement is done.",
    )

    files: Glob = Field(
        None, description="Glob patterns to include or exclude files from the package."
    )

    post_process: ConditionalList[PostProcess] = Field(
        [],
        description="Post-processing operations using regex replacements on files.",
    )


class BaseScript(StrictBaseModel):
    interpreter: NonEmptyStr | None = Field(
        default=None,
        description="The interpreter to use for the script.\n\nDefaults to `bash` on unix and `cmd.exe` on Windows.",
    )
    env: dict[NonEmptyStr, str] = Field(
        default={},
        description='the script environment.\n\nYou can use Jinja to pass through environments variables with the `env` object (e.g. `${{ env.get("MYVAR") }}`)',
    )
    secrets: ConditionalList[NonEmptyStr] = Field(
        default=[],
        description="Secrets that are set as environment variables but never shown in the logs or the environment.",
    )
    cwd: NonEmptyStr | None = Field(
        default=None,
        description="The working directory to use when executing the script.",
    )


class FileScript(BaseScript):
    file: PathNoBackslash | JinjaExpr = Field(
        description="The file to use as the script. Automatically adds the `bat` or `sh` to the filename on Windows or Unix respectively (if no file extension is given)."
    )


class ContentScript(BaseScript):
    content: str | ConditionalList[str] | None = Field(
        None,
        description="A string or list of strings that is the scripts contents. If omitted, the default `build.sh`/`build.bat` is used.",
    )


Script = FileScript | ContentScript


class Step(StrictBaseModel):
    run: str | ConditionalList[str] = Field(
        ..., description="The command, multiline string, or list of commands to run."
    )
    if_: NonEmptyStr | None = Field(
        None,
        alias="if",
        description='Selector expression that decides whether this step runs (e.g. `unix` or `target_platform == "linux-64"`). Do not wrap it in `${{ }}`.',
    )
    interpreter: NonEmptyStr | None = Field(
        None, description="The interpreter to use for this step."
    )
    cwd: NonEmptyStr | None = Field(
        None,
        description="Working directory for this step. Relative paths are resolved against the host prefix.",
    )
    env: dict[NonEmptyStr, str] = Field(
        default={}, description="Environment variables scoped to this step."
    )


class Variant(StrictBaseModel):
    use_keys: ConditionalList[NonEmptyStr] = Field(
        [],
        description="Keys to forcibly use for the variant computation (even if they are not in the dependencies)",
    )

    ignore_keys: ConditionalList[NonEmptyStr] = Field(
        [],
        description="Keys to forcibly ignore for the variant computation (even if they are in the dependencies)",
    )

    down_prioritize_variant: int | JinjaExpr = Field(
        0, description="used to prefer this variant less over other variants"
    )


class Python(StrictBaseModel):
    entry_points: ConditionalList[PythonEntryPoint] = Field(
        [],
    )

    use_python_app_entrypoint: bool | JinjaExpr = Field(
        default=False,
        description="Specifies if python.app should be used as the entrypoint on macOS. (macOS only)",
    )

    skip_pyc_compilation: ConditionalList[Glob] = Field(
        default=[], description="Skip compiling pyc for some files"
    )

    site_packages_path: str | JinjaExpr | None = Field(
        default=None,
        description="The path to the site-packages folder. This is advertised by Python to install noarch packages in the correct location. Only valid for a Python package.",
    )

    version_independent: bool | JinjaExpr = Field(
        default=False,
        description="Whether the package is version independent or not. This is useful for 'abi3' packages that are OS specific, but not Python version specific.",
    )


class PrefixDetection(StrictBaseModel):
    force_file_type: ForceFileType | None = Field(
        None, description="force the file type of the given files to be TEXT or BINARY"
    )
    ignore: bool | JinjaExpr | ConditionalList[PathNoBackslash] = Field(
        default=False, description="Ignore all or specific files for prefix replacement"
    )
    ignore_binary_files: bool | JinjaExpr = Field(
        default=False, description="Whether to detect binary files with prefix or not"
    )


class ForceFileType(StrictBaseModel):
    text: ConditionalList[Glob] = Field(default=[], description="force TEXT file type")
    binary: ConditionalList[Glob] = Field(default=[], description="force BINARY file type")


class DynamicLinking(StrictBaseModel):
    rpaths: ConditionalList[NonEmptyStr] = Field(
        default=["lib/"], description="linux only, list of rpaths (was rpath)"
    )
    binary_relocation: bool | JinjaExpr | ConditionalList[Glob] = Field(
        default=True,
        description="Whether to relocate binaries or not. If this is a list of paths then only the listed paths are relocated",
    )
    missing_dso_allowlist: ConditionalList[Glob] = Field(
        default=[],
        description="Allow linking against libraries that are not in the run requirements",
    )
    rpath_allowlist: ConditionalList[Glob] = Field(
        default=[],
        description="Allow runpath/rpath to point to these locations outside of the environment",
    )
    overdepending_behavior: Literal["ignore", "error"] = Field(
        "error",
        description="What to do when detecting overdepending. Overdepending means that a requirement a run requirement is specified but none of the artifacts from the build link against any of the shared libraries of the requirement.",
    )
    overlinking_behavior: Literal["ignore", "error"] = Field(
        "error",
        description="What to do when detecting overdepending. Overlinking occurs when an artifact links against a library that was not specified in the run requirements.",
    )


class IgnoreRunExports(StrictBaseModel):
    by_name: ConditionalList[NonEmptyStr] = Field(
        default=[], description="ignore run exports by name (e.g. `libgcc-ng`)"
    )
    from_package: ConditionalList[NonEmptyStr] = Field(
        default=[], description="ignore run exports that come from the specified packages"
    )


class StagingRequirements(StrictBaseModel):
    build: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Dependencies to install on the build platform architecture for the staging build.",
    )
    host: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Dependencies to install on the host platform architecture for the staging build.",
    )
    ignore_run_exports: IgnoreRunExports | None = Field(
        None, description="Ignore run-exports by name or from certain packages"
    )


#########################
# Requirements Section  #
#########################


# Name of an optional dependency group (extras) as defined by CEP 44.
ExtrasGroupName = constr(pattern=r"^[a-z0-9_.+-]{1,64}$")

Extras = Annotated[
    dict[ExtrasGroupName, ConditionalList[MatchSpec]],
    Field(json_schema_extra={"additionalProperties": False}),
]


class Requirements(StrictBaseModel):
    build: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Dependencies to install on the build platform architecture. Compilers, CMake, everything that needs to execute at build time.",
    )
    host: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Dependencies to install on the host platform architecture. All the packages that your build links against.",
    )
    run: ConditionalList[MatchSpec] | None = Field(
        None,
        description="Dependencies that should be installed alongside this package. Dependencies in the `host` section with `run_exports` are also automatically added here.",
    )
    run_constraints: ConditionalList[MatchSpec] | None = Field(
        None, description="constraints optional dependencies at runtime."
    )
    extras: Extras | None = Field(
        None,
        description="Optional dependency groups (CEP 44). Maps a group name to additional dependencies that are only installed when the group is selected via the `extras` MatchSpec keyword (e.g. `mypkg[extras=[group-name]]`).",
    )
    run_exports: ConditionalList[MatchSpec] | RunExports = Field(
        None, description="The run exports of this package"
    )
    ignore_run_exports: IgnoreRunExports | None = Field(
        None, description="Ignore run-exports by name or from certain packages"
    )


################
# Test Section #
################


class TestElementRequires(StrictBaseModel):
    build: ConditionalList[MatchSpec] | None = Field(
        None,
        description="extra requirements with build_platform architecture (emulators, ...)",
    )
    run: ConditionalList[MatchSpec] | None = Field(None, description="extra run dependencies")


class TestElementFiles(StrictBaseModel):
    source: ConditionalList[NonEmptyStr] | None = Field(
        None, description="extra files from $SRC_DIR"
    )
    recipe: ConditionalList[NonEmptyStr] | None = Field(
        None, description="extra files from $RECIPE_DIR"
    )


class ScriptTestElement(StrictBaseModel):
    script: str | Script | ConditionalList[NonEmptyStr] = Field(
        None, description="A script to run to perform the test."
    )
    requirements: TestElementRequires | None = Field(
        None, description="Additional dependencies to install before running the test."
    )
    files: TestElementFiles | None = Field(
        None, description="Additional files to include for the test."
    )


class PythonTestElementInner(StrictBaseModel):
    imports: ConditionalList[NonEmptyStr] = Field(
        None,
        description="A list of Python imports to check after having installed the built package.",
    )
    pip_check: bool = Field(
        default=True,
        description="Whether or not to run `pip check` during the Python tests.",
    )
    python_version: ConditionalList[NonEmptyStr] | None = Field(
        None,
        description="Python version(s) to test against. If not specified, the default python version is used.",
    )


class PythonTestElement(StrictBaseModel):
    python: PythonTestElementInner = Field(..., description="Python specific test configuration")


class PerlTestElementInner(StrictBaseModel):
    uses: ConditionalList[NonEmptyStr] = Field(
        ..., description="A list of Perl modules to check after having installed the built package."
    )


class PerlTestElement(StrictBaseModel):
    perl: PerlTestElementInner = Field(..., description="Perl specific test configuration")


class RTestElementInner(StrictBaseModel):
    libraries: ConditionalList[NonEmptyStr] = Field(
        ..., description="A list of R libraries to check after having installed the built package."
    )


class RTestElement(StrictBaseModel):
    r: RTestElementInner = Field(..., description="R specific test configuration")


class RubyTestElementInner(StrictBaseModel):
    requires: ConditionalList[NonEmptyStr] = Field(
        ..., description="A list of Ruby modules to check after having installed the built package."
    )


class RubyTestElement(StrictBaseModel):
    ruby: RubyTestElementInner = Field(..., description="Ruby specific test configuration")


class DownstreamTestElement(StrictBaseModel):
    downstream: MatchSpec = Field(
        ...,
        description="Install the package and use the output of this package to test if the tests in the downstream package still succeed.",
    )


class FileExistenceCheck(StrictBaseModel):
    exists: ConditionalList[NonEmptyStr] | None = Field(
        default=[],
        description="Files or glob patterns that must exist anywhere inside the package.",
    )
    not_exists: ConditionalList[NonEmptyStr] | None = Field(
        default=[],
        description="Files or glob patterns that must NOT exist anywhere inside the package.",
    )


# Type alias for file content test fields - can be either simple list or existence check dict
FileContentTest = ConditionalList[NonEmptyStr] | FileExistenceCheck


class PackageContentTestInner(StrictBaseModel):
    files: FileContentTest | None = Field(
        default=None,
        description="Files expectations for the whole package. Can be a list of files/globs or an object with exists/not_exists.",
    )
    include: FileContentTest | None = Field(
        default=[],
        description="Files that should be in the `include/` folder of the package. This folder is found under `$PREFIX/include` on Unix and `$PREFIX/Library/include` on Windows.",
    )
    site_packages: FileContentTest | None = Field(
        default=[],
        description="Files that should be in the `site-packages/` folder of the package. This folder is found under `$PREFIX/lib/pythonX.Y/site-packages` on Unix and `$PREFIX/Lib/site-packages` on Windows.",
    )
    bin: FileContentTest | None = Field(
        default=[],
        description="Files that should be in the `bin/` folder of the package. This folder is found under `$PREFIX/bin` on Unix. On Windows this searches for files in `%PREFIX`, `%PREFIX%/bin`, `%PREFIX%/Scripts`, `%PREFIX%/Library/bin`, `%PREFIX/Library/usr/bin` and  `%PREFIX/Library/mingw-w64/bin`.",
    )
    lib: ConditionalList[NonEmptyStr] | None = Field(
        default=[],
        description="Files that should be in the `lib/` folder of the package. This folder is found under `$PREFIX/lib` on Unix and %PREFIX%/Library/lib on Windows.",
    )
    strict: bool = Field(
        default=False,
        description="When true, the package must not contain any files other than those specified.",
    )


class PackageContentTest(StrictBaseModel):
    package_contents: PackageContentTestInner = Field(
        ..., description="Test if the package contains the specified files."
    )


TestElement = (
    ScriptTestElement
    | PythonTestElement
    | PerlTestElement
    | RTestElement
    | RubyTestElement
    | DownstreamTestElement
    | PackageContentTest
)

#########
# About #
#########


class About(StrictBaseModel):
    # URLs
    homepage: AnyHttpUrl | None = Field(None, description="Url of the homepage of the package.")
    repository: AnyHttpUrl | None = Field(
        None,
        description="Url that points to where the source code is hosted e.g. (github.com)",
    )
    documentation: AnyHttpUrl | None = Field(
        None, description="Url that points to where the documentation is hosted."
    )

    # License
    license_: str | None = Field(None, alias="license", description="An license in SPDX format.")
    license_file: ConditionalList[PathNoBackslash] | None = Field(
        None, description="Paths to the license files of this package."
    )
    license_family: str | None = Field(
        None, description="The license family (deprecated, but still used in some recipes)."
    )

    # purls
    purls: ConditionalList[str] | None = Field(None, description="Package URLs (purls) for the package.")

    # Text
    summary: str | None = Field(None, description="A short description of the package.")
    description: str | None = Field(
        None,
        description="Extended description of the package.",
    )


###########
# Outputs #
###########


class StagingBuild(StrictBaseModel):
    script: str | Script | ConditionalList[NonEmptyStr] | None = Field(
        None,
        description="The script to execute to invoke the staging build. Mutually exclusive with `steps`.",
    )
    steps: list[Step] | None = Field(
        None,
        description="Explicit build steps for the staging build (experimental). Mutually exclusive with `script`.",
    )


class StagingMeta(StrictBaseModel):
    name: NonEmptyStr = Field(..., description="Unique name for this staging cache.")


class StagingOutput(StrictBaseModel):
    staging: StagingMeta = Field(
        ..., description="Marks this output as a staging output with the given name."
    )
    source: ConditionalList[Source] | None = Field(
        None, description="The source items to be downloaded and used for the staging build."
    )
    requirements: StagingRequirements | None = Field(
        None, description="The dependencies needed for the staging build."
    )
    build: StagingBuild | None = Field(
        None, description="Build configuration for the staging output."
    )


class CacheInherit(StrictBaseModel):
    from_: NonEmptyStr = Field(
        ...,
        alias="from",
        description="Name of the staging cache to inherit from.",
    )
    run_exports: bool = Field(
        default=True,
        description="Whether to inherit run_exports from the staging cache.",
    )


class Output(StrictBaseModel):
    package: ComplexPackage | None = Field(
        None, description="The package name and version, this overwrites any top-level fields."
    )

    inherit: NonEmptyStr | CacheInherit | None = Field(
        None,
        description="Name of the staging cache to inherit from, or an object with `from` and `run_exports` options.",
    )

    source: ConditionalList[Source] | None = Field(
        None, description="The source items to be downloaded and used for the build."
    )
    build: Build | None = Field(None, description="Describes how the package should be build.")

    requirements: Requirements | None = Field(None, description="The package dependencies")

    tests: (
        list[TestElement | IfStatement[TestElement] | list[TestElement | IfStatement[TestElement]]]
        | None
    ) = Field(None, description="Tests to run after packaging")

    about: About | None = Field(
        None,
        description="A human readable description of the package information. The values here are merged with the top level `about` field.",
    )


#####################
# The Recipe itself #
#####################

SchemaVersion = Annotated[int, Field(ge=1, le=1)]


class BaseRecipe(StrictBaseModel):
    schema_: str | None = Field(
        SCHEMA_URI,
        alias="$schema",
        title="Schema",
        description="An identifier for the schema used to validate this recipe",
        json_schema_extra={"format": "uri-reference"},
    )

    schema_version: SchemaVersion = Field(
        1,
        description="The version of the YAML schema for a recipe. If the version is omitted it is assumed to be 1.",
    )

    context: dict[str, Any] | None = Field(
        None, description="Defines arbitrary key-value pairs for Jinja interpolation"
    )

    source: None | Source | IfStatement[Source] | list[Source | IfStatement[Source]] = Field(
        None, description="The source items to be downloaded and used for the build."
    )
    build: Build | None = Field(None, description="Describes how the package should be build.")

    about: About | None = Field(
        None, description="A human readable description of the package information"
    )
    extra: dict[str, Any] | None = Field(
        None,
        description="An set of arbitrary values that are included in the package manifest",
    )


class ComplexRecipe(BaseRecipe):
    recipe: ComplexPackage | None = Field(None, description="The package version.")

    outputs: ConditionalList[Output | StagingOutput] = Field(
        ..., description="A list of outputs that are generated for this recipe."
    )

    tests: ConditionalList[TestElement] | None = Field(
        None, description="Top-level tests that are inherited by outputs"
    )


class SimpleRecipe(BaseRecipe):
    package: SimplePackage = Field(..., description="The package name and version.")

    tests: ConditionalList[TestElement] | None = Field(
        None, description="Tests to run after packaging"
    )

    requirements: Requirements | None = Field(None, description="The package dependencies")


Recipe = TypeAdapter(SimpleRecipe | ComplexRecipe)


def top_level_schema() -> dict[str, Any]:
    schema = Recipe.json_schema()
    any_of = schema.pop("anyOf")
    return {**SCHEMA_HEADER, "oneOf": any_of, **schema}


def main() -> int:
    print(json.dumps(top_level_schema(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
