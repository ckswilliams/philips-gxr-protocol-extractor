#!/usr/bin/env bash
# attach_extract_ephemeral.sh (EVA_TEST fixed DB name)
# Purpose: Create a new temporary SQL Server 2022 container on Maryam, attach a database
#          from local MDF/NDF/LDF files (auto-detected), export two CSVs, and by default
#          remove the container afterwards. Optionally retain the container for further work.
#
# DB name is fixed to EVA_TEST to remain compatible with the manual process.
#
# Examples:
#   ./attach_extract_ephemeral.sh \
#       --data-dir /home/cwilliams/eva_data \
#       --outdir   /home/cwilliams/notebook_data
#
#   # Retain the container to extract more/different data later
#   ./attach_extract_ephemeral.sh \
#       --data-dir /home/cwilliams/eva_data \
#       --outdir   /home/cwilliams/notebook_data \
#       --retain

set -euo pipefail

DBNAME="EVA_TEST"                 # fixed
IMAGE="mcr.microsoft.com/mssql/server:2022-latest"
HOST_PORT=1433
DATA_DIR=""
OUTDIR=""
RETAIN=false

usage() {
  cat <<EOF
Usage: $0 --data-dir <PATH> --outdir <PATH> [options]

Required:
  --data-dir <PATH>        Local folder containing .mdf/.ndf/.ldf (on Maryam)
  --outdir   <PATH>        Host output folder where CSVs will be written

Options:
  --image <TAG>            SQL Server image (default: ${IMAGE})
  --port  <PORT>           Host port to map to 1433 (default: ${HOST_PORT})
  --retain                 Keep the container after the script finishes
  -h|--help                Show this help
EOF
}

# Parse args
while [[ $# -gt 0 ]]; do
  case "$1" in
    --data-dir) DATA_DIR=${2:-}; shift 2;;
    --outdir)   OUTDIR=${2:-};   shift 2;;
    --image)    IMAGE=${2:-};    shift 2;;
    --port)     HOST_PORT=${2:-};shift 2;;
    --retain)   RETAIN=true;     shift;;
    -h|--help)  usage; exit 0;;
    *) echo "Unknown argument: $1" >&2; usage; exit 1;;
  esac
done

# Validate inputs
if [[ -z "$DATA_DIR" || -z "$OUTDIR" ]]; then
  echo "Error: --data-dir and --outdir are required." >&2
  usage
  exit 1
fi
if [[ ! -d "$DATA_DIR" ]]; then
  echo "Error: data directory not found: $DATA_DIR" >&2
  exit 1
fi

# Prepare output dir
mkdir -p "$OUTDIR"

# Random container name and SA password
CONTAINER="sqltemp-$RANDOM-$$"
SA_PASS=$(set +o pipefail; tr -dc 'A-Za-z0-9!@#%^+=' </dev/urandom | head -c 24)

echo "Creating temporary container: $CONTAINER"

docker run -d \
  -e "ACCEPT_EULA=Y" \
  -e "MSSQL_SA_PASSWORD=$SA_PASS" \
  -p "$HOST_PORT:1433" \
  --name "$CONTAINER" \
  --hostname "$CONTAINER" \
  "$IMAGE" >/dev/null

cleanup() {
  if $RETAIN; then
    echo "\nContainer retained as requested: $CONTAINER"
    echo "SA password: $SA_PASS"
    echo "To exec a shell:   docker exec -it $CONTAINER bash"
    echo "To connect via sqlcmd inside: /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P '$SA_PASS'"
  else
    echo "\nCleaning up container $CONTAINER ..."
    if docker ps -q --filter name=^/"$CONTAINER"$ >/dev/null; then
      docker stop "$CONTAINER" >/dev/null 2>&1 || true
    fi
    docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
    echo "Container removed."
  fi
}
trap cleanup EXIT INT TERM

# Wait for SQL Server to accept connections
printf "Waiting for SQL Server to be ready"
for i in {1..60}; do
  if docker exec "$CONTAINER" /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P "$SA_PASS" -Q "SELECT 1" -b -l 5 >/dev/null 2>&1; then
    echo; echo "SQL Server is ready."
    break
  fi
  printf "."; sleep 2
  if [[ $i -eq 60 ]]; then echo; echo "Timed out waiting for SQL Server." >&2; exit 1; fi
done

# Apply writethrough / FUA settings and trace flag 3979 to prevent
# "file not found" errors when attaching databases from copied files.
echo "Applying mssql-conf writethrough settings and trace flag 3979..."
docker exec --user root "$CONTAINER" bash -c "
  set -e
  /opt/mssql/bin/mssql-conf traceflag 3979 on
  /opt/mssql/bin/mssql-conf set control.alternatewritethrough 0
  /opt/mssql/bin/mssql-conf set control.writethrough 1
"

echo "Restarting SQL Server to apply settings..."
docker restart "$CONTAINER" >/dev/null

printf "Waiting for SQL Server to be ready after restart"
for i in {1..60}; do
  if docker exec "$CONTAINER" /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P "$SA_PASS" -Q "SELECT 1" -b -l 5 >/dev/null 2>&1; then
    echo; echo "SQL Server is ready."
    break
  fi
  printf "."; sleep 2
  if [[ $i -eq 60 ]]; then echo; echo "Timed out waiting for SQL Server after restart." >&2; exit 1; fi
done

# Copy database files into the container then move to /var/opt/mssql/data/
# where the SQL Server service process (uid 10001, gid 0) can access them.
# chown fails without CAP_CHOWN, so use chmod 770 instead — files are owned
# by root:root (gid 0) and the mssql service runs with gid 0, so group rwx is sufficient.
BASENAME=$(basename "$DATA_DIR")
echo "Copying $DATA_DIR -> $CONTAINER:/tmp/$BASENAME"
docker cp "$DATA_DIR" "$CONTAINER":/tmp/ >/dev/null

docker exec --user root "$CONTAINER" bash -c "
  set -e
  mkdir -p /var/opt/mssql/data
  cp -r /tmp/$BASENAME /var/opt/mssql/data/
  chmod -R 777 /var/opt/mssql/data/$BASENAME
"

FILE_DIR="/var/opt/mssql/data/$BASENAME"

echo "Attaching database [$DBNAME] from $FILE_DIR"

docker exec --user root "$CONTAINER" bash -c "
  DIR='$FILE_DIR'
  DB='$DBNAME'

  echo '-- files in '\$DIR:
  ls -la \"\$DIR\"

  # Build file lists using find; newline-separated, no null-delimiter mapfile needed
  mdfs=\$(find \"\$DIR\" -maxdepth 1 -iname '*.mdf' ! -iname '*.bak' | sort)
  ndfs=\$(find \"\$DIR\" -maxdepth 1 -iname '*.ndf' | sort)
  ldfs=\$(find \"\$DIR\" -maxdepth 1 -iname '*.ldf' | sort)

  if [[ -z \"\$mdfs\" ]]; then
    echo 'ERROR: No MDF found in '\$DIR >&2
    exit 1
  fi

  sql=\"CREATE DATABASE [\$DB] ON \"
  first=true
  while IFS= read -r f; do
    [[ -z \"\$f\" ]] && continue
    \$first && first=false || sql+=\", \"
    sql+=\"(FILENAME = '\$f')\"
  done <<< \"\$mdfs\"
  while IFS= read -r f; do
    [[ -z \"\$f\" ]] && continue
    sql+=\", (FILENAME = '\$f')\"
  done <<< \"\$ndfs\"

  first_ldf=\$(echo \"\$ldfs\" | head -1)
  if [[ -n \"\$first_ldf\" ]]; then
    sql+=\" LOG ON (FILENAME = '\$first_ldf') FOR ATTACH;\"
  else
    sql+=\" FOR ATTACH_REBUILD_LOG;\"
  fi

  echo \"-- Generated on \$(date -u)\" > /var/opt/mssql/attach.sql
  echo \"\$sql\" >> /var/opt/mssql/attach.sql
  echo '-- SQL to execute:'
  cat /var/opt/mssql/attach.sql

  /opt/mssql-tools18/bin/sqlcmd -C -S localhost -U sa -P '$SA_PASS' -i /var/opt/mssql/attach.sql -b
  echo 'sqlcmd exit code: '\$?
"

echo "Database [$DBNAME] attached successfully."

echo "Exporting CSVs inside container..."
docker exec -i "$CONTAINER" tee /var/opt/mssql/sqlgen.sql > /dev/null <<SQLGEN
USE [${DBNAME}];
SELECT
  [dbo].[ExpoStepXGenModes].ExpoStepXGenModeName AS genSetName,
  [dbo].[ExpoStepXGenModes].[ExpoStepXGenModeID] AS genSetID,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].PTCType,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoAbsolutekV AS kV,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoAbsolutemAs AS mAs,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoAbsolutemA AS mA,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoAbsolutems AS ms,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoFilterID AS Filter,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoFocus AS Focus,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoAECMode AS AEC,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].SupportedExpoGrid AS Grid,
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoTargetIndex AS EI_T
FROM [dbo].[ExpoStepXGenModes]
LEFT JOIN [dbo].[ExpoStepPTCTypesWithAbsoluteValues] ON
  [dbo].[ExpoStepPTCTypesWithAbsoluteValues].ExpoStepXGenModeID = [dbo].[ExpoStepXGenModes].ExpoStepXGenModeID
ORDER BY genSetID, genSetName, PTCType;
SQLGEN

docker exec -i "$CONTAINER" tee /var/opt/mssql/sqlview.sql > /dev/null <<SQLVIEW
USE [${DBNAME}];
SELECT
  [dbo].[MenuApplGroups].GenericName AS anatomical_region,
  [dbo].[MenuAppls].GenericName AS examination_type,
  [dbo].[MenuProcs].GenericName AS view_type,
  [dbo].[Procedures].ProcName,
  [dbo].[ExpoStepXGenModes].ExpoStepXGenModeName AS genSetName,
  [dbo].[ExpoStepXGenModes].[ExpoStepXGenModeID] AS genSetID
FROM [dbo].[MenuAppls]
LEFT JOIN [dbo].[MenuApplGroups]
  ON [dbo].[MenuAppls].ApplGroupMenuID = [dbo].[MenuApplGroups].ApplGroupMenuID
LEFT JOIN [dbo].[MenuProcs]
  ON [dbo].[MenuProcs].ApplMenuID = [dbo].[MenuAppls].ApplMenuID
LEFT JOIN [dbo].[Procedures]
  ON [dbo].[Procedures].ProcID = [dbo].[MenuProcs].PreferredProcID
LEFT JOIN [dbo].[ExpoStepXGenModes]
  ON [dbo].[Procedures].ExpoStepXGenModeID = [dbo].[ExpoStepXGenModes].ExpoStepXGenModeID
ORDER BY anatomical_region, examination_type, view_type, genSetID, genSetName;
SQLVIEW

docker exec "$CONTAINER" /opt/mssql-tools18/bin/sqlcmd \
  -C -S localhost -U sa -P "$SA_PASS" \
  -i /var/opt/mssql/sqlgen.sql -o /var/opt/mssql/data/evagendata.csv -W -w 999 -s','
docker exec "$CONTAINER" /opt/mssql-tools18/bin/sqlcmd \
  -C -S localhost -U sa -P "$SA_PASS" \
  -i /var/opt/mssql/sqlview.sql -o /var/opt/mssql/data/evaviewdata.csv -W -w 999 -s','

echo "Copying CSVs to host: $OUTDIR"
docker cp "$CONTAINER":/var/opt/mssql/data/evagendata.csv "$OUTDIR" >/dev/null

docker cp "$CONTAINER":/var/opt/mssql/data/evaviewdata.csv "$OUTDIR" >/dev/null

echo "Exports copied to: \n  $OUTDIR/evagendata.csv\n  $OUTDIR/evaviewdata.csv"

echo "Done."
