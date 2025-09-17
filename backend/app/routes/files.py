from fastapi import APIRouter, HTTPException, status, Depends, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from app.supabase_client import upload_file_from_bytes, get_public_url, delete_file, list_files
from app.schemas import FileUploadResponse, BaseResponse
from app.routes.auth import get_current_user
from app.utils.helpers import generate_uuid, validate_image_file, compress_image
from typing import List, Optional
import logging
import os
from io import BytesIO
import mimetypes

logger = logging.getLogger(__name__)
router = APIRouter()

# Configuration
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
ALLOWED_DOCUMENT_TYPES = {"application/pdf", "text/plain", "application/msword", 
                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
BUCKET_NAME = "issue-images"


@router.post("/upload/image", response_model=FileUploadResponse)
async def upload_issue_image(
    file: UploadFile = File(...),
    compress: bool = Form(True),
    max_width: int = Form(1920),
    max_height: int = Form(1080),
    quality: int = Form(85),
    current_user: dict = Depends(get_current_user)
):
    """Upload an image file for issues."""
    try:
        user_id = current_user["profile"]["id"]
        
        # Validate file
        if not file.content_type or file.content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid file type. Allowed types: {', '.join(ALLOWED_IMAGE_TYPES)}"
            )
        
        # Read file content
        file_content = await file.read()
        
        # Check file size
        if len(file_content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum allowed size of {MAX_FILE_SIZE // (1024*1024)}MB"
            )
        
        # Validate image file
        if not validate_image_file(file_content):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or corrupted image file"
            )
        
        # Compress image if requested
        if compress:
            try:
                file_content = compress_image(
                    file_content, 
                    max_width=max_width, 
                    max_height=max_height,
                    quality=quality
                )
                logger.info(f"Image compressed: original size unknown, compressed size {len(file_content)} bytes")
            except Exception as e:
                logger.warning(f"Image compression failed, using original: {str(e)}")
        
        # Generate unique filename
        file_extension = os.path.splitext(file.filename)[1] if file.filename else ".jpg"
        unique_filename = f"{user_id}/{generate_uuid()}{file_extension}"
        
        # Upload to Supabase storage
        file_url = upload_file_from_bytes(
            bucket=BUCKET_NAME,
            file_name=unique_filename,
            file_bytes=file_content,
            content_type=file.content_type
        )
        
        logger.info(f"Image uploaded successfully: {unique_filename} by user {user_id}")
        
        return FileUploadResponse(
            success=True,
            message="Image uploaded successfully",
            file_url=file_url,
            file_name=unique_filename,
            file_size=len(file_content),
            content_type=file.content_type
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to upload image: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload image"
        )


@router.post("/upload/document", response_model=FileUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user)
):
    """Upload a document file."""
    try:
        user_role = current_user["profile"]["role"]
        user_id = current_user["profile"]["id"]
        
        # Only staff, supervisors, and admins can upload documents
        if user_role not in ["staff", "supervisor", "admin"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to upload documents"
            )
        
        # Validate file type
        if not file.content_type or file.content_type not in ALLOWED_DOCUMENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid file type. Allowed types: {', '.join(ALLOWED_DOCUMENT_TYPES)}"
            )
        
        # Read file content
        file_content = await file.read()
        
        # Check file size
        if len(file_content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds maximum allowed size of {MAX_FILE_SIZE // (1024*1024)}MB"
            )
        
        # Generate unique filename
        file_extension = os.path.splitext(file.filename)[1] if file.filename else ".pdf"
        unique_filename = f"documents/{user_id}/{generate_uuid()}{file_extension}"
        
        # Upload to Supabase storage
        file_url = upload_file_from_bytes(
            bucket=BUCKET_NAME,
            file_name=unique_filename,
            file_bytes=file_content,
            content_type=file.content_type
        )
        
        logger.info(f"Document uploaded successfully: {unique_filename} by user {user_id}")
        
        return FileUploadResponse(
            success=True,
            message="Document uploaded successfully",
            file_url=file_url,
            file_name=unique_filename,
            file_size=len(file_content),
            content_type=file.content_type
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to upload document: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload document"
        )


@router.post("/upload/multiple", response_model=List[FileUploadResponse])
async def upload_multiple_files(
    files: List[UploadFile] = File(...),
    compress_images: bool = Form(True),
    current_user: dict = Depends(get_current_user)
):
    """Upload multiple files at once."""
    try:
        user_id = current_user["profile"]["id"]
        
        if len(files) > 5:  # Limit to 5 files per request
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maximum 5 files allowed per request"
            )
        
        upload_results = []
        
        for file in files:
            try:
                # Determine file type and validate
                if file.content_type in ALLOWED_IMAGE_TYPES:
                    # Process as image
                    file_content = await file.read()
                    
                    if len(file_content) > MAX_FILE_SIZE:
                        upload_results.append(FileUploadResponse(
                            success=False,
                            message=f"File {file.filename} exceeds size limit",
                            file_url="",
                            file_name=file.filename or "unknown"
                        ))
                        continue
                    
                    # Validate and optionally compress image
                    if not validate_image_file(file_content):
                        upload_results.append(FileUploadResponse(
                            success=False,
                            message=f"Invalid image file: {file.filename}",
                            file_url="",
                            file_name=file.filename or "unknown"
                        ))
                        continue
                    
                    if compress_images:
                        try:
                            file_content = compress_image(file_content)
                        except Exception as e:
                            logger.warning(f"Failed to compress {file.filename}: {str(e)}")
                    
                    # Upload image
                    file_extension = os.path.splitext(file.filename)[1] if file.filename else ".jpg"
                    unique_filename = f"{user_id}/{generate_uuid()}{file_extension}"
                    
                    file_url = upload_file_from_bytes(
                        bucket=BUCKET_NAME,
                        file_name=unique_filename,
                        file_bytes=file_content,
                        content_type=file.content_type
                    )
                    
                    upload_results.append(FileUploadResponse(
                        success=True,
                        message="Image uploaded successfully",
                        file_url=file_url,
                        file_name=unique_filename,
                        file_size=len(file_content),
                        content_type=file.content_type
                    ))
                
                elif file.content_type in ALLOWED_DOCUMENT_TYPES:
                    # Process as document (only for authorized users)
                    if current_user["profile"]["role"] not in ["staff", "supervisor", "admin"]:
                        upload_results.append(FileUploadResponse(
                            success=False,
                            message=f"Not authorized to upload document: {file.filename}",
                            file_url="",
                            file_name=file.filename or "unknown"
                        ))
                        continue
                    
                    file_content = await file.read()
                    
                    if len(file_content) > MAX_FILE_SIZE:
                        upload_results.append(FileUploadResponse(
                            success=False,
                            message=f"File {file.filename} exceeds size limit",
                            file_url="",
                            file_name=file.filename or "unknown"
                        ))
                        continue
                    
                    # Upload document
                    file_extension = os.path.splitext(file.filename)[1] if file.filename else ".pdf"
                    unique_filename = f"documents/{user_id}/{generate_uuid()}{file_extension}"
                    
                    file_url = upload_file_from_bytes(
                        bucket=BUCKET_NAME,
                        file_name=unique_filename,
                        file_bytes=file_content,
                        content_type=file.content_type
                    )
                    
                    upload_results.append(FileUploadResponse(
                        success=True,
                        message="Document uploaded successfully",
                        file_url=file_url,
                        file_name=unique_filename,
                        file_size=len(file_content),
                        content_type=file.content_type
                    ))
                
                else:
                    upload_results.append(FileUploadResponse(
                        success=False,
                        message=f"Unsupported file type: {file.content_type}",
                        file_url="",
                        file_name=file.filename or "unknown"
                    ))
            
            except Exception as e:
                logger.error(f"Failed to upload {file.filename}: {str(e)}")
                upload_results.append(FileUploadResponse(
                    success=False,
                    message=f"Upload failed for {file.filename}: {str(e)}",
                    file_url="",
                    file_name=file.filename or "unknown"
                ))
        
        successful_uploads = sum(1 for result in upload_results if result.success)
        logger.info(f"Multiple file upload: {successful_uploads}/{len(files)} successful by user {user_id}")
        
        return upload_results
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to upload multiple files: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload files"
        )


@router.delete("/delete/{file_path:path}")
async def delete_uploaded_file(
    file_path: str,
    current_user: dict = Depends(get_current_user)
):
    """Delete an uploaded file."""
    try:
        user_role = current_user["profile"]["role"]
        user_id = current_user["profile"]["id"]
        
        # Check if user owns the file or has admin privileges
        if user_role != "admin" and not file_path.startswith(f"{user_id}/"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to delete this file"
            )
        
        # Delete file from storage
        success = delete_file(BUCKET_NAME, file_path)
        
        if success:
            logger.info(f"File deleted: {file_path} by user {user_id}")
            return BaseResponse(
                success=True,
                message="File deleted successfully"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="File not found or already deleted"
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete file {file_path}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete file"
        )


@router.get("/list")
async def list_user_files(
    folder: Optional[str] = None,
    current_user: dict = Depends(get_current_user)
):
    """List files uploaded by the current user."""
    try:
        user_role = current_user["profile"]["role"]
        user_id = current_user["profile"]["id"]
        
        # Determine folder path
        if user_role == "admin":
            folder_path = folder or ""
        else:
            folder_path = f"{user_id}/"
            if folder:
                folder_path += folder.strip("/") + "/"
        
        # List files
        files = list_files(BUCKET_NAME, folder_path)
        
        # Process file information
        processed_files = []
        for file_info in files:
            if file_info.get("name") and not file_info["name"].endswith("/"):  # Skip folders
                file_data = {
                    "name": file_info["name"],
                    "size": file_info.get("metadata", {}).get("size", 0),
                    "created_at": file_info.get("created_at"),
                    "updated_at": file_info.get("updated_at"),
                    "content_type": file_info.get("metadata", {}).get("mimetype"),
                    "public_url": get_public_url(BUCKET_NAME, file_info["name"])
                }
                processed_files.append(file_data)
        
        return {
            "success": True,
            "folder": folder_path,
            "files": processed_files,
            "total": len(processed_files)
        }
        
    except Exception as e:
        logger.error(f"Failed to list files: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to list files"
        )


@router.get("/info")
async def get_upload_info():
    """Get upload configuration information."""
    return {
        "max_file_size_mb": MAX_FILE_SIZE // (1024 * 1024),
        "allowed_image_types": list(ALLOWED_IMAGE_TYPES),
        "allowed_document_types": list(ALLOWED_DOCUMENT_TYPES),
        "max_files_per_request": 5,
        "compression_available": True,
        "supported_features": [
            "image_compression",
            "multiple_upload",
            "file_validation",
            "user_folders"
        ]
    }


@router.get("/validate")
async def validate_file_url(
    file_url: str,
    current_user: dict = Depends(get_current_user)
):
    """Validate if a file URL is accessible and belongs to the user."""
    try:
        user_role = current_user["profile"]["role"]
        user_id = current_user["profile"]["id"]
        
        # Extract file path from URL
        if BUCKET_NAME not in file_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid file URL"
            )
        
        # Simple URL validation (you might want to implement more robust checking)
        url_parts = file_url.split(f"{BUCKET_NAME}/")
        if len(url_parts) != 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid file URL format"
            )
        
        file_path = url_parts[1]
        
        # Check ownership (unless admin)
        if user_role != "admin" and not file_path.startswith(f"{user_id}/"):
            return {
                "valid": False,
                "accessible": False,
                "owned": False,
                "message": "File does not belong to current user"
            }
        
        # Try to get public URL (this validates existence)
        try:
            public_url = get_public_url(BUCKET_NAME, file_path)
            return {
                "valid": True,
                "accessible": True,
                "owned": True,
                "file_path": file_path,
                "public_url": public_url
            }
        except Exception:
            return {
                "valid": False,
                "accessible": False,
                "owned": file_path.startswith(f"{user_id}/") if user_role != "admin" else True,
                "message": "File not found or not accessible"
            }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to validate file URL: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to validate file URL"
        )