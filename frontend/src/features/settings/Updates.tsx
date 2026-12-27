import { useMutation, useSuspenseQuery } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { checkForUpdates, type Release } from "../../api/client";
import { statusQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { ProblemBox } from "../../components/ProblemBox";
import { checksumOf } from "../../lib/checksum";
import { formatDate, formatSize } from "../../lib/format";

const LINK = "font-medium text-accent underline underline-offset-2 hover:text-accent-dark";

function Outside({ to, children }: { to: string; children: string }) {
  return (
    <a href={to} target="_blank" rel="noreferrer" className={LINK}>
      {children}
    </a>
  );
}

/** Compares the file that the browser has downloaded with the published checksum. It is only read, never opened. */
function FileCheck({ checksum }: { checksum: string }) {
  const id = useId();
  const check = useMutation({ mutationFn: async (file: File) => (await checksumOf(file)) === checksum });
  return (
    <div className="mt-1">
      <label htmlFor={id} className="mr-2">
        The downloaded file:
      </label>
      <input
        id={id}
        type="file"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) check.mutate(file);
        }}
      />
      <p aria-live="polite" className="mt-1">
        {check.isPending && "Checking ..."}
        {check.data === true && (
          <span className="font-medium text-emerald-800">This is the published file, complete and unchanged.</span>
        )}
        {check.data === false && (
          <span className="font-medium text-red-800">
            This is not the published file, or the download is incomplete. Do not open it. Delete it and download it again.
          </span>
        )}
        {check.isError && <span className="font-medium text-red-800">The file could not be read.</span>}
      </p>
    </div>
  );
}

function Steps({ release }: { release: Release }) {
  const { file } = release;
  if (!file) {
    return <p>There is no package for this computer in this version. The page of the version has all files.</p>;
  }
  return (
    <ol className="list-decimal space-y-1.5 pl-5">
      <li>
        <Link to="/backup" className={LINK}>
          Make a backup
        </Link>
        . The update makes a safety copy as well, before it changes the database.
      </li>
      <li>
        <Outside to={file.address}>{`Download ${file.name}`}</Outside> ({formatSize(file.size_bytes)}).
      </li>
      <li>
        {file.sha256 ? (
          <>
            Check the file before you open it.
            <FileCheck checksum={file.sha256} />
          </>
        ) : (
          "No checksum was published for this file, so it cannot be checked here."
        )}
      </li>
      {file.name.endsWith(".zip") ? (
        <li>
          Right-click the file, choose "Extract All", and double-click "Set up" in the new folder. Afterwards you can delete
          the folder of the old version.
        </li>
      ) : (
        <li>
          Double-click the file, drag "Personal Finance Manager" onto "Applications", and choose "Replace". Then open it from
          there.
        </li>
      )}
    </ol>
  );
}

function Newest({ release }: { release: Release | null }) {
  const { data: status } = useSuspenseQuery(statusQuery);
  if (!release) return <p>No version has been published there yet.</p>;
  if (!release.is_newer) {
    return (
      <p>
        <span className="font-medium text-emerald-800">You have the newest version.</span> The latest published one is{" "}
        {release.version}, from {formatDate(release.published_at)}. <Outside to={release.page}>What is new</Outside>
      </p>
    );
  }
  return (
    <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-3">
      <p className="mb-2">
        <span className="font-medium">Version {release.version} is available,</span> from {formatDate(release.published_at)}.
        You have version {status.version}. <Outside to={release.page}>What is new</Outside>
      </p>
      <Steps release={release} />
      <p className="mt-2">
        The new version stops this one and finds your data. Your accounts, entries and settings are kept.
      </p>
    </div>
  );
}

/** Asks only when the button is pressed. The application never downloads or installs anything by itself. */
export function Updates() {
  const { data: status } = useSuspenseQuery(statusQuery);
  const check = useMutation({ mutationFn: checkForUpdates });
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          isBusy={check.isPending}
          onClick={() => {
            if (!check.isPending) check.mutate();
          }}
        >
          {check.isPending ? "Checking ..." : "Check for updates"}
        </Button>
        <span>
          Installed version: <span className="font-medium">{status.version}</span>
        </span>
      </div>
      <p className="mt-2 text-slate-600">
        This asks GitHub for the newest version. It happens only when you press the button, and nothing about you or your data
        is sent. Everything else works without the internet.
      </p>
      <div className="mt-2">
        {check.data && <Newest release={check.data.newest} />}
        {check.error && <ProblemBox problem={check.error} />}
      </div>
    </>
  );
}
